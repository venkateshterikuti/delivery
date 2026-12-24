"""Offline reconstruction. No URL, credentials, authentication or live transport."""
PARTY_ROLE_TYPES = (
    "CorrespondentLender", "HousingCounselingAgency", "LoanSeller",
    "MortgageBroker", "ServiceProvider", "SubmittingParty",
)


class FMAPIError(RuntimeError):
    pass


def create_cte_client(*args, **kwargs):
    raise FMAPIError("Live access is disabled. Use the in-process mock.")
