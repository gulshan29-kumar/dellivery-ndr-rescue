import re
from collections.abc import Awaitable
from typing import Any, Protocol

class PincodeChecker(Protocol):
    def __call__(self, api_key: str, pincode: str) -> Awaitable[dict[str, Any]]: ...


async def _check_with_tms(api_key: str, pincode: str) -> dict[str, Any]:
    from backend.tms_client import check_pincode

    return await check_pincode(api_key, pincode)


class PincodeService:
    def __init__(
        self,
        checker: PincodeChecker | None = None,
        *,
        fallback_checker: PincodeChecker | None = None,
        offline: bool = False,
    ) -> None:
        self.checker = checker if checker is not None else _check_with_tms
        self.fallback_checker = fallback_checker
        self.offline = offline

    async def check(self, api_key: str, pincode: str) -> dict[str, Any]:
        if re.fullmatch(r"[1-9][0-9]{5}", pincode) is None:
            raise ValueError(
                "pincode must contain exactly six digits and start from 1-9"
            )
        if self.offline:
            if self.fallback_checker is None:
                raise RuntimeError("offline pincode checking requires a fallback checker")
            return await self.fallback_checker(api_key, pincode)
        return await self.checker(api_key, pincode)


async def check_pincode(
    api_key: str,
    pincode: str,
    *,
    checker: PincodeChecker | None = None,
    fallback_checker: PincodeChecker | None = None,
    offline: bool = False,
) -> dict[str, Any]:
    service = PincodeService(
        checker,
        fallback_checker=fallback_checker,
        offline=offline,
    )
    return await service.check(api_key, pincode)
