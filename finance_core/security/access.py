"""Access-control policy with explicit public and private deployment modes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

AccessMode = Literal["public", "private"]

_INT_RE = re.compile(r"^-?[0-9]+$")


class AccessConfigError(ValueError):
    """Raised when access-control configuration is invalid or ambiguous."""


def parse_id_set(raw: str | None, *, field_name: str, allow_zero: bool = False) -> frozenset[int]:
    """Parse a comma-separated list of integer Telegram IDs, failing closed on malformed tokens."""
    if raw is None:
        return frozenset()

    stripped = raw.strip()
    if not stripped:
        return frozenset()

    parsed: set[int] = set()
    for part in stripped.split(","):
        token = part.strip().strip("'\"")
        if not token:
            continue
        if not _INT_RE.fullmatch(token):
            raise AccessConfigError(f"Invalid integer ID in {field_name}: {token!r}")
        value = int(token)
        if value == 0 and not allow_zero:
            raise AccessConfigError(f"Zero ID is not permitted in {field_name}.")
        parsed.add(value)

    if not parsed:
        raise AccessConfigError(f"{field_name} is set but contains no valid integer IDs.")

    return frozenset(parsed)


@dataclass(frozen=True)
class AccessPolicy:
    """Immutable access-control policy shared across PTB and Cloudflare runtimes."""

    mode: AccessMode
    allowed_chat_ids: frozenset[int]
    admin_user_ids: frozenset[int]
    warnings: tuple[str, ...] = ()

    @classmethod
    def from_values(
        cls,
        access_mode: str | None,
        allowed_chat_ids_raw: str | None,
        admin_user_ids_raw: str | None = None,
    ) -> AccessPolicy:
        """Build an AccessPolicy from environment/binding strings with fail-closed validation."""
        warnings: list[str] = []
        mode_raw = (access_mode or "").strip().lower()
        admin_ids = parse_id_set(admin_user_ids_raw, field_name="ADMIN_USER_IDS", allow_zero=False)

        if mode_raw == "private":
            allowed_ids = parse_id_set(allowed_chat_ids_raw, field_name="ALLOWED_CHAT_IDS", allow_zero=False)
            if not allowed_ids:
                raise AccessConfigError("ACCESS_MODE=private requires a non-empty ALLOWED_CHAT_IDS.")
            return cls(mode="private", allowed_chat_ids=allowed_ids, admin_user_ids=admin_ids)

        if mode_raw == "public":
            if allowed_chat_ids_raw and allowed_chat_ids_raw.strip():
                warnings.append("ALLOWED_CHAT_IDS is ignored when ACCESS_MODE=public.")
            return cls(
                mode="public",
                allowed_chat_ids=frozenset(),
                admin_user_ids=admin_ids,
                warnings=tuple(warnings),
            )

        if mode_raw == "":
            if allowed_chat_ids_raw is None or not allowed_chat_ids_raw.strip():
                warnings.append(
                    "ACCESS_MODE is unset and ALLOWED_CHAT_IDS is empty; defaulting to public mode. "
                    "Set ACCESS_MODE=public explicitly."
                )
                return cls(
                    mode="public",
                    allowed_chat_ids=frozenset(),
                    admin_user_ids=admin_ids,
                    warnings=tuple(warnings),
                )

            ids = parse_id_set(allowed_chat_ids_raw, field_name="ALLOWED_CHAT_IDS", allow_zero=True)
            if 0 in ids:
                warnings.append("ALLOWED_CHAT_IDS=0 is deprecated for public mode; set ACCESS_MODE=public instead.")
                return cls(
                    mode="public",
                    allowed_chat_ids=frozenset(),
                    admin_user_ids=admin_ids,
                    warnings=tuple(warnings),
                )

            return cls(
                mode="private",
                allowed_chat_ids=ids,
                admin_user_ids=admin_ids,
                warnings=tuple(warnings),
            )

        raise AccessConfigError("ACCESS_MODE must be 'public' or 'private'.")

    def is_chat_authorized(self, chat_id: int | None) -> bool:
        """Return True if the chat ID is permitted under the active policy."""
        if chat_id is None or isinstance(chat_id, bool):
            return False
        if self.mode == "public":
            return True
        return chat_id in self.allowed_chat_ids

    def is_admin(self, user_id: int | None) -> bool:
        """Return True if the user ID is a configured administrator."""
        if user_id is None or isinstance(user_id, bool):
            return False
        return bool(self.admin_user_ids) and user_id in self.admin_user_ids

    def can_view_admin_stats(self, user_id: int | None, chat_type: str | None) -> tuple[bool, str | None]:
        """Authorize /admin stats: must be an admin and in a private chat."""
        if not self.is_admin(user_id):
            return False, "Access denied."
        if (chat_type or "").lower() != "private":
            return False, "Admin commands are only available in private chats."
        return True, None
