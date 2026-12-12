class InvalidPromptParamsError(ValueError):
    """The prompt name is unknown or a required argument is missing.

    Direct callers catch it as a `ValueError`; the `prompts/get` handler turns it into `INVALID_PARAMS`.
    """
