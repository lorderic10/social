"""Read-only status of unfinished requests from the retired onboarding flow."""

KIND = "team_invite"


def progress(service) -> dict:
    pending = [
        {key: row[key] for key in ("handle", "state", "updated_at")}
        for row in service.vault.list(KIND)
        if row["state"] in ("paused", "waiting", "uncertain")
    ]
    return {"pending": pending}
