"""Controlled domain errors for render-plan construction."""


class RenderPlanError(RuntimeError):
    """Base class for expected renderer-plan failures."""


class RenderPlanValidationError(RenderPlanError):
    """Raised when a render plan or its source contract is invalid."""


class RenderPlanExistsError(RenderPlanError):
    """Raised when render_plan.json exists without explicit overwrite."""


class RenderAssetMismatchError(RenderPlanError):
    """Raised when video-plan and asset-manifest scenes do not correspond."""


class RenderAssetIntegrityError(RenderPlanError):
    """Raised when a selected local asset fails path, size or hash checks."""
