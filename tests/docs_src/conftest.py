import os

# Some examples read this on import, which is before any fixture runs.
os.environ["BOOKSHOP_STORE_KEY"] = "a" * 32
