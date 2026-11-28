class ProviderError(RuntimeError):
    pass


class BookNotFound(LookupError):
    pass


class OverviewUnavailable(ValueError):
    pass


class OverviewGenerationFailed(RuntimeError):
    pass


class PdfPageNotFound(LookupError):
    pass
