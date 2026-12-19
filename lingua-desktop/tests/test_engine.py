import tempfile, wave
from pathlib import Path
import unittest
import numpy as np
from engine import reconcile, numbers, write_wave, export_docx, extract
from docx import Document
class Tests(unittest.TestCase):
    def test_ocr_reconcile(self):
        self.assertEqual(reconcile("Digital line","Digital line\nCaption 42"),"Digital line\nCaption 42")
    def test_numbers(self):self.assertEqual(numbers("10 2 2"),["10","2","2"])
    def test_wav(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"a.wav";write_wave(p,np.ones(16000,dtype=np.float32)*.25)
            with wave.open(str(p)) as w:self.assertEqual(w.getframerate(),16000);self.assertEqual(w.getnframes(),16000)
    def test_docx(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"x.docx";d=Document();d.add_heading("Report",1);d.add_paragraph("Sample");d.add_table(rows=1,cols=1).cell(0,0).text="45";d.save(p)
            blocks,_,_=extract(p,"eng",lambda x:None);self.assertTrue(any(b["text"]=="45" for b in blocks))
            for b in blocks:b["out"]=b["text"]
            out=Path(t)/"out.docx";export_docx(blocks,out);self.assertEqual(Document(out).tables[0].cell(0,0).text,"45")
if __name__=="__main__":unittest.main()
