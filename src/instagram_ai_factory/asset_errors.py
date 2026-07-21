"""Safe domain errors exposed by the asset pipeline."""


class AssetPipelineError(RuntimeError):
    """Base class for controlled asset-pipeline failures."""


class MissingPexelsApiKeyError(AssetPipelineError):
    """Raised when Pexels is selected without its environment key."""


class AssetProviderError(AssetPipelineError):
    """Raised when an asset provider cannot complete an operation."""


class AssetSearchError(AssetProviderError):
    """Raised for controlled stock-search failures."""


class AssetDownloadError(AssetProviderError):
    """Raised for controlled download failures."""


class AssetValidationError(AssetPipelineError):
    """Raised for invalid asset input, files or contracts."""


class MissingProductAssetError(AssetPipelineError):
    """Raised when complete materialization requires a missing product image."""


class AssetPackageExistsError(AssetPipelineError):
    """Raised when asset outputs exist without explicit overwrite permission."""
