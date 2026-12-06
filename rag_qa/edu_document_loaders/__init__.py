"""课程文档加载器。"""

from .edu_docloader import OCRDOCLoader
from .edu_imgloader import OCRIMGLoader
from .edu_pdfloader import OCRPDFLoader
from .edu_pptloader import OCRPPTLoader

__all__ = ["OCRDOCLoader", "OCRIMGLoader", "OCRPDFLoader", "OCRPPTLoader"]
