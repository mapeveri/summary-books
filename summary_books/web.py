from .adapters import ai
from .adapters.http import create_web_app
from .adapters.pdf_export import overview_pdf
from .bootstrap import LocalLibrary


def create_app(data_dir=None):
    local = LocalLibrary.open(data_dir)
    return create_web_app(local.repository, local.repository, local.documents, ai, overview_pdf)
