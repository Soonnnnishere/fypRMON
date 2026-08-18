def current_user() -> dict:
    """Phase-2 seam: JWT verify + RBAC. Pass-through in Phase 1.

    Phase 2 will parse/verify a signed JWT and enforce roles from the
    system_users table; for now every caller is treated as SuperAdmin.
    """
    return {"username": "SuperAdmin", "role": "admin"}
