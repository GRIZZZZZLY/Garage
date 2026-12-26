"""Дополнительная проверка разбивки PDF, только при наличии QtPdf у разработчика."""

from dataclasses import replace
from tempfile import TemporaryDirectory
from pathlib import Path
from qa.offline import install
from PySide6.QtPdf import QPdfDocument
from qa.qt_tests import APP, ROOT, C
from garage_qt.simulation import Simulation
from garage_qt.reports import to_pdf
from garage.brief import report


def main():
    install()
    lab = Simulation()
    assert lab.verify()
    sid = lab.finish(lab.begin(), False)
    item = replace(
        lab.check(sid),
        memo="<script>наблюдение</script> " + "Показание" * 78 + " КОНЕЦЗАМЕТКИ",
    )
    with TemporaryDirectory(dir=ROOT / "tmp") as tmp:
        for shop in (False, True):
            html = report(item, shop, True, lab.book.entries(item.vehicle_id).values())
            assert "&lt;script&gt;" in html and "<script>" not in html
            path = Path(tmp) / "Пример.pdf"
            to_pdf(path, html)
            doc = QPdfDocument(APP)
            buffer = C.QBuffer(doc)
            buffer.setData(path.read_bytes())
            assert buffer.open(C.QIODevice.ReadOnly)
            doc.load(buffer)
            assert doc.status() == QPdfDocument.Status.Ready
            assert doc.pageCount() >= 2
            pages = []
            for n in range(doc.pageCount()):
                rect = doc.pagePointSize(n)
                assert abs(rect.width() - 595) < 2 and abs(rect.height() - 842) < 2
                content = doc.getAllText(n).text()
                assert content.strip()
                pages.append(content)
            text = "".join(pages)
            for key in ("P0301", "P0133", "КОНЕЦЗАМЕТКИ", "уточнить", "сервисе"):
                assert key in text, key
            print(
                "Сервис" if shop else "Владелец",
                "· А4 · страниц",
                len(pages),
                "· оба кода, конец заметки и заключение прочитаны",
            )
            doc.close()


if __name__ == "__main__":
    main()
