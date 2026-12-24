class SegreportError(Exception):
    # base class for user-facing errors
    pass


class PairingError(SegreportError):
    pass


class DataValidationError(SegreportError):
    pass


class ExportError(SegreportError):
    """A requested native DOCX/PDF export cannot be produced."""

    pass
