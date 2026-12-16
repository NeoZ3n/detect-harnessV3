"""Read a user-provisioned credential only when a connection needs it."""

import os
import re

_REFERENCE = re.compile(r"(win:)?(DEFORGE_KEY_[A-Z0-9_]{1,64})")
_UNAVAILABLE = "The selected credential is unavailable or malformed."


def _windows_password(target: str) -> str:
    """Read an existing generic password under the current Windows account."""
    import ctypes as ct
    from ctypes import wintypes as wt

    class Credential(ct.Structure):
        _fields_ = [
            ("Flags", wt.DWORD),
            ("Type", wt.DWORD),
            ("TargetName", wt.LPWSTR),
            ("Comment", wt.LPWSTR),
            ("LastWritten", wt.FILETIME),
            ("CredentialBlobSize", wt.DWORD),
            ("CredentialBlob", ct.c_void_p),
            ("Persist", wt.DWORD),
            ("AttributeCount", wt.DWORD),
            ("Attributes", ct.c_void_p),
            ("TargetAlias", wt.LPWSTR),
            ("UserName", wt.LPWSTR),
        ]

    api = ct.WinDLL("advapi32.dll", winmode=0x00000800)  # System32 only
    pointer = ct.POINTER(Credential)
    read = api.CredReadW
    read.argtypes = (wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.POINTER(pointer))
    read.restype = wt.BOOL
    free = api.CredFree
    free.argtypes = (ct.c_void_p,)
    free.restype = None

    result = pointer()
    if not read(target, 1, 0, ct.byref(result)) or not result:  # CRED_TYPE_GENERIC
        raise ValueError(_UNAVAILABLE)
    try:
        entry = result.contents
        size = entry.CredentialBlobSize
        # CredReadW returns a byte count. A terminator is optional for generic blobs.
        if not entry.CredentialBlob or size == 0 or size % 2 or size > 5 * 512:
            raise ValueError(_UNAVAILABLE)
        raw = ct.string_at(entry.CredentialBlob, size)
        return raw.decode("utf-16-le", errors="strict").removesuffix("\x00")
    finally:
        free(result)


def read_credential(reference: str) -> str:
    """Resolve an environment key or a win: key without prompting or writing."""
    if reference == "":
        return ""
    match = _REFERENCE.fullmatch(reference) if isinstance(reference, str) else None
    if not match:
        raise ValueError("Invalid credential reference.")
    prefix, name = match.groups()
    if prefix and os.name != "nt":
        raise ValueError("Windows Credential Manager requires Windows.")
    try:
        value = _windows_password("deforge/" + name) if prefix else os.environ.get(name)
    except Exception:
        # Library errors and decoding errors may contain sensitive input.
        raise ValueError(_UNAVAILABLE) from None
    if not value or "\x00" in value:
        raise ValueError(_UNAVAILABLE)
    return value
