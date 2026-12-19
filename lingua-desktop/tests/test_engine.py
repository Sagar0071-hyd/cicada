import tempfile, wave, os
from pathlib import Path
import unittest
import numpy as np
from engine import reconcile, numbers, write_wave, export_docx, extract, recognize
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
    def test_real_image_and_scanned_pdf(self):
        from PIL import Image, ImageDraw, ImageFont
        import pymupdf
        from engine import ocr
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            image=Image.new("RGB",(1300,400),"white")
            draw=ImageDraw.Draw(image)
            font=ImageFont.load_default(size=58)
            draw.text((50,60),"REGULATORY REPORT 2026",font=font,fill="black")
            draw.text((50,160),"Batch number 12345",font=font,fill="black")
            text,confidence=ocr(image,"eng")
            self.assertIn("12345",text)
            self.assertGreater(confidence,65)
            img=p/"scan.png";image.save(img)
            pdf=p/"scan.pdf"
            with pymupdf.open() as d:
                page=d.new_page(width=650,height=200);page.insert_image(page.rect,filename=str(img));d.save(pdf)
            blocks,coverage,warnings=extract(pdf,"eng",lambda msg:None)
            self.assertIn("12345"," ".join(b["text"] for b in blocks))
            self.assertTrue(any("OCR confidence" in line for line in coverage))
    def test_real_whisper_sample(self):
        model=os.environ.get("LINGUA_TEST_MODEL")
        sample=os.environ.get("LINGUA_TEST_AUDIO")
        if not model or not sample:self.skipTest("Speech test fixtures not configured")
        with wave.open(sample,"rb") as w:
            self.assertEqual(w.getframerate(),16000)
            self.assertEqual(w.getnchannels(),1)
            pcm=np.frombuffer(w.readframes(w.getnframes()),dtype="<i2").astype(np.float32)/32768
        result=recognize(pcm,model,"en").lower()
        self.assertIn("country",result)
        self.assertIn("ask",result)
if __name__=="__main__":unittest.main()
