from .bootstrap import LocalLibrary
from .infrastructure.chat_completions_editor import ChatCompletionsEditor
from .infrastructure.http.routes import create_web_app
from .infrastructure.pymupdf_guide_writer import PyMuPDFGuideWriter


def create_app(data_dir=None):
    local = LocalLibrary.open(data_dir)
    return create_web_app(
        local.repository, local.repository, local.reader, local.uploader,
        ChatCompletionsEditor(), PyMuPDFGuideWriter(),
    )
