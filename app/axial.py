from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AxialCode:
    code: str
    description: str
    keywords: tuple[str, ...]


# Fixed taxonomy: max 5 codes.
AXIAL_CODES: tuple[AxialCode, ...] = (
    AxialCode(
        code="AX01",
        description="USB key not detected by device",
        keywords=("not detected", "not recognized", "usb key not working", "device not seeing"),
    ),
    AxialCode(
        code="AX02",
        description="PIN, certificate, or credential failure",
        keywords=(
            "pin",
            "forgot pin",
            "forgot my pin",
            "certificate",
            "credential",
            "authentication failed",
            "sign in failed",
            "sign-on fails",
            "sign on fails",
            "login fails",
            "cannot sign in",
            "can't sign in",
            "multiple tries",
            "too many attempts",
            "lockout",
            "locked",
            "account locked",
            "unlock",
            "reset pin",
        ),
    ),
    AxialCode(
        code="AX03",
        description="New sign-on device request or product understanding query",
        keywords=(
            "new device",
            "new sign-on device",
            "new sign-on device request",
            "sample request",
            "sample new sign-on device",
            "sample key",
            "demo",
            "trial key",
            "understand product",
            "product info",
            "product overview",
            "overview",
            "services",
            "services provided",
            "service offerings",
            "capabilities",
            "features",
            "benefits",
            "compliance benefits",
            "compliance",
            "audit",
            "audit readiness",
            "do you support",
            "supported environments",
            "environments",
            "azure ad",
            "hybrid directory",
            "hybrid directories",
            "how it works",
            "tell me about",
        ),
    ),
    AxialCode(
        code="AX04",
        description="Operating system or browser compatibility issue",
        keywords=("windows", "mac", "linux", "browser", "compatibility"),
    ),
    AxialCode(
        code="AX05",
        description="General or out-of-scope request",
        keywords=("other", "general", "unknown"),
    ),
)


USB_SIGNON_KEYWORDS: tuple[str, ...] = (
    "usb key",
    "yubikey",
    "security key",
    "smart card",
    "sign on",
    "sign-on",
    "login",
    "log in",
    "authentication key",
)


PRODUCT_INTENT_KEYWORDS: tuple[str, ...] = (
    "product overview",
    "overview",
    "new sign-on device",
    "sample device",
    "sample key",
    "demo",
    "trial",
    "pilot",
    "how it works",
    "tell me about",
    "what is xsignon",
    "xsignon",
    "onboarding",
    "use cases",
    "services",
    "service offerings",
    "capabilities",
    "features",
    "benefits",
    "compliance benefits",
    "compliance",
    "audit",
    "audit readiness",
    "do you support",
    "supported environments",
    "environments",
    "azure ad",
    "hybrid directory",
    "hybrid directories",
)


def is_usb_signon_related(text: str) -> bool:
    normalized = text.lower()
    return any(keyword in normalized for keyword in USB_SIGNON_KEYWORDS)


def is_product_overview_request(text: str) -> bool:
    normalized = text.lower()
    return any(keyword in normalized for keyword in PRODUCT_INTENT_KEYWORDS)


def classify_axial_code(text: str) -> AxialCode:
    normalized = text.lower()
    for code in AXIAL_CODES:
        if any(keyword in normalized for keyword in code.keywords):
            return code
    return AXIAL_CODES[-1]


def axial_by_code(code: str) -> AxialCode:
    for item in AXIAL_CODES:
        if item.code == code:
            return item
    return AXIAL_CODES[-1]
