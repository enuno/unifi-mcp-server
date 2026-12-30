"""IPv6 configuration of a gateway-managed network.

Field names and limits come from "Network IPv6 Configuration" in the Network
11.1.61 OpenAPI schema. Updates are merge patches: an omitted field keeps its
stored value and ``null`` clears an optional one.
"""

import copy
import ipaddress
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

# Fields that belong to one interface type only; each type requires its own.
_INTERFACE_TYPE_FIELDS: dict[str, tuple[str, ...]] = {
    "PREFIX_DELEGATION": ("prefixDelegationWanInterfaceId",),
    "STATIC": ("hostIpAddress", "prefixLength"),
}

# Default for fields that may be omitted but not set to null.
_OMITTED: Any = None


def _ipv6_address(value: str) -> str:
    address = ipaddress.IPv6Address(value)
    if address.scope_id is not None:
        raise ValueError("a zone ID is not allowed")
    return str(address)


def _ipv6_subnet(value: str) -> str:
    if "/" not in value:
        raise ValueError("a prefix length is required, such as fd00::1/64")
    subnet = ipaddress.IPv6Interface(value)
    if subnet.scope_id is not None:
        raise ValueError("a zone ID is not allowed")
    return str(subnet)


def _ipv6_suffix(value: str) -> str:
    # The schema does not define the format, so accept "::1000" and "1000" and
    # send the value as written. "::192.0.2.1" is valid IPv6, but here it means
    # that an IPv4 address was given by mistake.
    if "." in value:
        raise ValueError("an IPv6 suffix is required, such as ::1000")
    _ipv6_address(value if "::" in value else f"::{value}")
    return value


IPv6AddressStr = Annotated[str, AfterValidator(_ipv6_address)]
IPv6SubnetStr = Annotated[str, AfterValidator(_ipv6_subnet)]
IPv6SuffixStr = Annotated[str, AfterValidator(_ipv6_suffix)]


class _Patch(BaseModel):
    """Base for partial input: unknown fields are errors, unset fields stay unset.

    A field typed without ``None`` can be omitted but not cleared, and reads as
    ``None`` when omitted. Use ``to_payload()`` rather than the attributes.
    """

    model_config = ConfigDict(extra="forbid")


class IPv6AddressSuffixRangePatch(_Patch):
    """DHCPv6 pool bounds."""

    start: IPv6SuffixStr = Field(default=_OMITTED, min_length=1)
    stop: IPv6SuffixStr = Field(default=_OMITTED, min_length=1)


class IPv6DHCPConfigurationPatch(_Patch):
    """DHCPv6 server settings."""

    ip_address_suffix_range: IPv6AddressSuffixRangePatch = Field(
        default=_OMITTED, alias="ipAddressSuffixRange"
    )
    lease_time_seconds: int = Field(default=_OMITTED, alias="leaseTimeSeconds", ge=0, le=31536000)


class IPv6ClientAddressAssignmentPatch(_Patch):
    """How clients obtain an address: SLAAC, DHCPv6 or both."""

    slaac_enabled: bool = Field(default=_OMITTED, alias="slaacEnabled")
    dhcp_configuration: IPv6DHCPConfigurationPatch | None = Field(None, alias="dhcpConfiguration")


class IPv6RouterAdvertisementPatch(_Patch):
    """Router advertisement settings."""

    priority: Literal["LOW", "MEDIUM", "HIGH"] = Field(default=_OMITTED)


class NetworkIPv6Patch(_Patch):
    """Requested change to a network's ``ipv6Configuration``."""

    interface_type: Literal["PREFIX_DELEGATION", "STATIC"] = Field(
        default=_OMITTED, alias="interfaceType"
    )
    client_address_assignment: IPv6ClientAddressAssignmentPatch = Field(
        default=_OMITTED, alias="clientAddressAssignment"
    )
    router_advertisement: IPv6RouterAdvertisementPatch | None = Field(
        None, alias="routerAdvertisement"
    )
    dns_server_ip_addresses_override: list[IPv6AddressStr] | None = Field(
        None, alias="dnsServerIpAddressesOverride", min_length=1, max_length=4
    )
    additional_host_ip_subnets: list[IPv6SubnetStr] | None = Field(
        None, alias="additionalHostIpSubnets", min_length=1, max_length=4
    )
    prefix_delegation_wan_interface_id: UUID = Field(
        default=_OMITTED, alias="prefixDelegationWanInterfaceId"
    )
    host_ip_address: IPv6AddressStr = Field(default=_OMITTED, alias="hostIpAddress")
    prefix_length: int = Field(default=_OMITTED, alias="prefixLength", ge=64, le=127)

    @model_validator(mode="after")
    def _fields_match_interface_type(self) -> "NetworkIPv6Patch":
        if self.interface_type is not None:
            _refuse_foreign_fields(self.interface_type, self.to_payload())
        return self

    def to_payload(self) -> dict[str, Any]:
        """Return only the fields the caller supplied, under their API names."""
        return self.model_dump(mode="json", by_alias=True, exclude_unset=True)


def _foreign_fields(interface_type: str) -> list[str]:
    return [
        field
        for other, fields in _INTERFACE_TYPE_FIELDS.items()
        if other != interface_type
        for field in fields
    ]


def _refuse_foreign_fields(interface_type: str, patch: dict[str, Any]) -> None:
    foreign = [field for field in _foreign_fields(interface_type) if field in patch]
    if foreign:
        raise ValueError(f"{', '.join(foreign)} cannot be used with interfaceType {interface_type}")


def _merge(stored: Any, patch: dict[str, Any]) -> dict[str, Any]:
    merged = dict(stored) if isinstance(stored, dict) else {}
    for key, value in patch.items():
        if value is None:
            merged.pop(key, None)
        elif isinstance(value, dict):
            merged[key] = _merge(merged.get(key), value)
        else:
            merged[key] = value
    return merged


def _lookup(value: Any, path: str) -> Any:
    for key in path.split("."):
        value = value.get(key) if isinstance(value, dict) else None
    return value


def merge_ipv6_configuration(
    stored: dict[str, Any] | None, patch: NetworkIPv6Patch
) -> dict[str, Any]:
    """Apply a patch to the stored configuration and check the result is complete.

    Stored fields this module does not know are kept. Changing the interface
    type drops the previous type's prefix source.

    Args:
        stored: The network's current ``ipv6Configuration``, if it has one
        patch: The requested change

    Returns:
        The complete ``ipv6Configuration`` to send

    Raises:
        ValueError: If the result is incomplete or inconsistent
    """
    changes = patch.to_payload()
    base = copy.deepcopy(stored) if stored else {}
    if "interfaceType" in changes and changes["interfaceType"] != base.get("interfaceType"):
        for field in _foreign_fields(changes["interfaceType"]):
            base.pop(field, None)

    merged = _merge(base, changes)
    interface_type = merged.get("interfaceType")
    if interface_type:
        _refuse_foreign_fields(interface_type, changes)

    required = [
        "interfaceType",
        "clientAddressAssignment.slaacEnabled",
        *_INTERFACE_TYPE_FIELDS.get(interface_type or "", ()),
    ]
    assignment = merged.get("clientAddressAssignment") or {}
    if assignment.get("dhcpConfiguration") is not None:
        dhcp = "clientAddressAssignment.dhcpConfiguration"
        required += [
            f"{dhcp}.ipAddressSuffixRange.start",
            f"{dhcp}.ipAddressSuffixRange.stop",
            f"{dhcp}.leaseTimeSeconds",
        ]
    if merged.get("routerAdvertisement") is not None:
        required.append("routerAdvertisement.priority")

    missing = [path for path in required if _lookup(merged, path) is None]
    if missing:
        raise ValueError(f"the resulting IPv6 configuration is missing {', '.join(missing)}")
    if not assignment["slaacEnabled"] and assignment.get("dhcpConfiguration") is None:
        raise ValueError("clients need SLAAC, a DHCPv6 configuration, or both")
    return merged
