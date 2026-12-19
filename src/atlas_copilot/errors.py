class AtlasError(Exception):
    """Base class for Atlas domain errors."""


class ValidationError(AtlasError, ValueError):
    """A domain object contains invalid data."""


class RecoverableError(AtlasError):
    """An operation may succeed after the caller takes another action."""


class NotFoundError(RecoverableError):
    """A requested domain record does not exist."""


class DependencyError(RecoverableError):
    """An external dependency prevented an operation from completing."""

class IngestionError(AtlasError):
    """An ingestion source or corpus could not be processed safely."""