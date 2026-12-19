import sys, os, threading, queue, time, subprocess, urllib.request
from pathlib import Path
import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal, QTimer, Qt
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QTabWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,QLineEdit,QPlainTextEdit,QFileDialog,QMessageBox,QCheckBox,QProgressBar,QFormLayout,QTableWidget,QTableWidgetItem)
from engine import client,translate,extract,export_docx,numbers,recognize,tesseract_path,whisper_binary
LANGS={"Auto-detect":"auto","English":"en","Hindi":"hi","Telugu":"te","Tamil":"ta","Chinese":"zh","Japanese":"ja","Korean":"ko","French":"fr","German":"de","Spanish":"es","Portuguese":"pt","Arabic":"ar","Russian":"ru","Italian":"it","Vietnamese":"vi","Thai":"th","Indonesian":"id","Dutch":"nl","Polish":"pl","Bengali":"bn","Marathi":"mr","Urdu":"ur"}
MODELS={"Ling":"Ling-3.1-flash","OpenAI":"gpt-4o-mini","OpenRouter":"openai/gpt-4o-mini","ZenMux":"inclusionai/ling-3.0-flash","Local / custom":"qwen2.5:7b"}
class Events(QObject):
    status=Signal(str,str)
    done=Signal(str,object)
    hotkey=Signal()
    audio=Signal(str,float)
class App(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle("Lingua AI Desktop");self.resize(1150,800)
        self.ev=Events();self.ev.status.connect(self.show_status);self.ev.done.connect(self.completed);self.ev.hotkey.connect(self.hotkey);self.ev.audio.connect(self.level)
        self.tabs=QTabWidget();self.setCentralWidget(self.tabs)
        self.statuses={};self.blocks=[];self.warnings=[];self.docpath="";self.docbusy=False;self.translated=False
        self.stream=None;self.record_mode=None;self.audio_queue=queue.Queue();self.buffers=[];self.pending=0;self.live_q=queue.Queue();self.live_active=False;self.live_rows=[];self.live_errors=0;self.session=None;self.paste_pending=False;self.listener=None
        self.make_doc();self.make_speech("live","Live AI Translation");self.make_speech("voice","Voice Dictation");self.make_settings()
        self.timer=QTimer(self);self.timer.timeout.connect(self.poll);self.timer.start(100)
        self.setStyleSheet("QMainWindow,QWidget{background:#f6f8fc;color:#17334e;font-size:14px} QTabBar::tab{padding:14px 20px;background:#e0eaf8} QTabBar::tab:selected{background:#2457ce;color:white} QPushButton{padding:9px 14px;background:#2457ce;color:white;border:0;border-radius:6px} QPushButton:disabled{background:#9aaabd} QLineEdit,QComboBox,QPlainTextEdit,QTableWidget{background:white;border:1px solid #c6d4e5;border-radius:5px;padding:5px} QLabel{padding:2px}")
        self.refresh_devices()
    def pane(self,title):
        w=QWidget();v=QVBoxLayout(w);v.addWidget(QLabel("<h2>"+title+"</h2>"));self.tabs.addTab(w,title);return v
    def status(self,v,k):
        s=QLabel("Ready.");s.setWordWrap(True);v.addWidget(s);self.statuses[k]=s
    def show_status(self,k,s): self.statuses[k].setText(s)
    def row(self,v,*widgets):
        r=QHBoxLayout()
        for w in widgets:r.addWidget(w)
        v.addLayout(r)
    def button(self,text,fn):
        b=QPushButton(text);b.clicked.connect(fn);return b
    def combo(self,values,default=None):
        c=QComboBox();c.addItems(values)
        if default:c.setCurrentText(default)
        return c
    def make_doc(self):
        v=self.pane("Document Translation");v.addWidget(QLabel("Full-page OCR and digital text extraction • review and translate • Word export"))
        self.ds=self.combo(list(LANGS),"Auto-detect");self.dt=self.combo(list(LANGS)[1:],"English")
        self.ol=QLineEdit("eng");self.ol.setPlaceholderText("Tesseract language codes e.g. eng+hin+tel+deu")
        self.df=QLabel("No file selected");self.row(v,QLabel("Source"),self.ds,QLabel("Target"),self.dt)
        self.row(v,QLabel("OCR language codes"),self.ol,self.button("Choose document",self.select_doc),self.df)
        self.extract_b=self.button("Scan & extract",self.scan);self.trans_b=self.button("Translate all",self.translate_doc);self.export_b=self.button("Export Word",self.save_doc)
        self.trans_b.setEnabled(False);self.export_b.setEnabled(False);self.row(v,self.extract_b,self.trans_b,self.export_b)
        self.table=QTableWidget(0,3);self.table.setHorizontalHeaderLabels(["Location","Source (editable)","Translation (editable)"]);self.table.horizontalHeader().setStretchLastSection(True);self.table.setColumnWidth(0,190);self.table.setColumnWidth(1,380);self.table.itemChanged.connect(self.edited);v.addWidget(self.table,2)
        self.cover=QPlainTextEdit();self.cover.setReadOnly(True);self.cover.setPlaceholderText("OCR coverage, failures and QA warnings");v.addWidget(self.cover,1);self.status(v,"doc")
    def select_doc(self):
        if self.docbusy:return
        path,_=QFileDialog.getOpenFileName(self,"Choose document","","Documents (*.pdf *.docx *.xlsx *.txt *.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)")
        if path:self.docpath=path;self.df.setText(Path(path).name);self.blocks=[];self.table.setRowCount(0);self.cover.clear();self.translated=False;self.trans_b.setEnabled(False);self.export_b.setEnabled(False)
    def run(self,k,fn):
        def worker():
            try:self.ev.done.emit(k,fn())
            except Exception as e:self.ev.done.emit(k,e)
        threading.Thread(target=worker,daemon=True).start()
    def scan(self):
        if self.docbusy or not self.docpath:return self.show_status("doc","Choose a document first.")
        self.docbusy=True;self.translated=False;self.extract_b.setEnabled(False);self.trans_b.setEnabled(False);self.export_b.setEnabled(False);self.table.setEnabled(False)
        p,l=self.docpath,self.ol.text().strip()
        self.run("docscan",lambda:extract(p,l,lambda msg:self.ev.status.emit("doc",msg)))
    def fill_table(self):
        self.table.blockSignals(True);self.table.setRowCount(len(self.blocks))
        for i,b in enumerate(self.blocks):
            for j,t in enumerate((b["label"],b["text"],b["out"] or "")):
                item=QTableWidgetItem(t)
                if j==0:item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(i,j,item)
        self.table.blockSignals(False)
    def edited(self,item):
        if item.row()>=len(self.blocks):return
        if item.column()==1:self.blocks[item.row()]["text"]=item.text();self.translated=False;self.export_b.setEnabled(False)
        elif item.column()==2:self.blocks[item.row()]["out"]=item.text()
    def ai(self):
        return client(self.provider.currentText(),self.key.text(),self.model.text().strip(),self.base.text())
    def translate_doc(self):
        if self.docbusy or not self.blocks:return
        self.docbusy=True;self.translated=False;self.extract_b.setEnabled(False);self.trans_b.setEnabled(False);self.export_b.setEnabled(False);self.table.setEnabled(False)
        src,dst,gloss=self.ds.currentText(),self.dt.currentText(),self.gloss.toPlainText()
        try:c=None if src==dst else self.ai()
        except Exception as e:self.completed("doctrans",e);return
        def task():
            qa=[]
            for i,b in enumerate(self.blocks):
                self.ev.status.emit("doc",f"Translating {i+1}/{len(self.blocks)}")
                b["out"]=b["text"] if src==dst else translate(c,b["text"],src,dst,gloss)
                if numbers(b["text"])!=numbers(b["out"]):qa.append(b["label"]+": numeric values differ")
            return qa
        self.run("doctrans",task)
    def save_doc(self):
        if not self.translated:return
        if self.warnings and QMessageBox.question(self,"Review warnings","Extraction or translation warnings remain. Have you reviewed the original and corrected the output?")!=QMessageBox.Yes:return
        p,_=QFileDialog.getSaveFileName(self,"Export translated document",str(Path(self.docpath).with_suffix(""))+"-translated.docx","Word (*.docx)")
        if p:
            try:export_docx(self.blocks,p);self.show_status("doc","Saved "+p)
            except Exception as e:self.show_status("doc",str(e))
    def make_speech(self,k,title):
        v=self.pane(title)
        source=self.combo(list(LANGS),"Auto-detect");setattr(self,k+"src",source)
        target=self.combo(list(LANGS)[1:],"English");setattr(self,k+"dst",target)
        device=self.combo(["Default microphone"]);setattr(self,k+"dev",device)
        if k=="live":self.row(v,QLabel("Speaking language"),source,QLabel("Translation language"),target)
        else:self.row(v,QLabel("Dictation language"),source)
        self.row(v,QLabel("Audio input"),device,self.button("Refresh devices",self.refresh_devices))
        meter=QProgressBar();meter.setRange(0,100);meter.setFormat("Microphone level %p%");setattr(self,k+"meter",meter);v.addWidget(meter)
        start=self.button("Start recording",lambda:self.start(k));stop=self.button("Stop & finish",self.stop);stop.setEnabled(False)
        setattr(self,k+"start",start);setattr(self,k+"stop",stop)
        self.row(v,self.button("Check microphone",lambda:self.mic_test(k)),start,stop,self.button("Clear",lambda:self.clear(k)))
        if k=="live":
            orig=QPlainTextEdit();orig.setReadOnly(True);orig.setPlaceholderText("Original transcript")
            self.liveorig=orig;out=QPlainTextEdit();out.setPlaceholderText("Translated transcript");self.liveout=out;self.row(v,orig,out)
            self.row(v,self.button("Read translation aloud",self.speak),self.button("Copy translation",lambda:self.copy(k)),self.button("Export bilingual Word",lambda:self.export_speech(k)),self.button("Open native Cicada",self.open_cicada))
        else:
            out=QPlainTextEdit();out.setPlaceholderText("Dictated text appears here; edit or copy");self.voiceout=out;v.addWidget(out)
            self.auto=QCheckBox("Automatically paste when recording was started by global shortcut (requires OS accessibility permission)");v.addWidget(self.auto)
            self.format=self.combo(["Verbatim","Smart cleanup","Professional AI"]);self.row(v,self.format,self.button("Apply formatting",self.refine),self.button("Copy",lambda:self.copy(k)),self.button("Export Word",lambda:self.export_speech(k)))
        self.status(v,k)
    def make_settings(self):
        v=self.pane("Settings");f=QFormLayout();self.provider=self.combo(list(MODELS),"OpenAI");self.model=QLineEdit(MODELS["OpenAI"]);self.provider.currentTextChanged.connect(lambda x:self.model.setText(MODELS[x]))
        self.key=QLineEdit();self.key.setEchoMode(QLineEdit.Password);self.base=QLineEdit("http://127.0.0.1:11434/v1")
        self.gloss=QPlainTextEdit();self.gloss.setMaximumHeight(110);self.whisper=QLineEdit();self.tesseract=QLineEdit(tesseract_path())
        saved_model=Path.home()/".lingua-ai"/"models"/"ggml-base.bin"
        if saved_model.is_file():self.whisper.setText(str(saved_model))
        f.addRow("Translation provider",self.provider);f.addRow("Model",self.model);f.addRow("API key (memory only)",self.key);f.addRow("Custom endpoint",self.base);f.addRow("Terminology glossary",self.gloss);f.addRow("Whisper GGML model",self.whisper);f.addRow("Tesseract executable (optional path)",self.tesseract);v.addLayout(f)
        self.row(v,self.button("Choose Whisper model",self.select_model),self.button("Download multilingual base model",self.download_model),self.button("Test AI provider",self.test_ai))
        self.row(v,self.button("Enable global dictation shortcut",self.enable_hotkey),self.button("Disable shortcut",self.disable_hotkey),self.button("Check OCR dependency",self.check_ocr))
        v.addWidget(QLabel("Global shortcut: Ctrl+Shift+D (Windows), Cmd+Shift+D (macOS). Explicitly grant microphone and accessibility permissions. The native Cicada app is required for meeting/system audio features."));self.status(v,"settings");v.addStretch()
        self.tesseract.editingFinished.connect(self.set_tess)
    def set_tess(self):
        import pytesseract
        pytesseract.pytesseract.tesseract_cmd=self.tesseract.text().strip() or tesseract_path()
    def check_ocr(self):
        try:
            self.set_tess();import pytesseract
            self.show_status("settings","Tesseract "+str(pytesseract.get_tesseract_version())+"; languages: "+", ".join(pytesseract.get_languages()))
        except Exception as e:self.show_status("settings","Install Tesseract and requested language packs, or select the executable. "+str(e))
    def select_model(self):
        p,_=QFileDialog.getOpenFileName(self,"Select Whisper GGML model","","GGML model (*.bin)")
        if p:self.whisper.setText(p)
    def download_model(self):
        folder=Path.home()/".lingua-ai"/"models";folder.mkdir(parents=True,exist_ok=True);p=folder/"ggml-base.bin"
        def task():
            if not p.exists():
                temp=p.with_suffix(".part")
                with urllib.request.urlopen("https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin",timeout=60) as response,open(temp,"wb") as f:
                    import shutil
                    shutil.copyfileobj(response,f)
                if temp.stat().st_size<100000000:raise RuntimeError("Model download incomplete.")
                temp.replace(p)
            return str(p)
        self.show_status("settings","Downloading model (~142 MB).");self.run("model",task)
    def test_ai(self):
        try:c=self.ai()
        except Exception as e:self.show_status("settings",str(e));return
        self.run("ai",lambda:translate(c,"Bonjour, merci.","French","English"))
    def refresh_devices(self):
        try:
            self.devices=[(i,d["name"]) for i,d in enumerate(sd.query_devices()) if d["max_input_channels"]>0]
            for k in ("live","voice"):
                c=getattr(self,k+"dev");c.clear();c.addItem("Default microphone",None)
                for i,n in self.devices:c.addItem(n,i)
        except Exception as e:self.show_status("settings","Audio devices: "+str(e))
    def open_stream(self,k,callback):
        dev=getattr(self,k+"dev").currentData()
        try:
            s=sd.InputStream(samplerate=16000,channels=1,dtype="float32",device=dev,callback=callback);s.start();return s,16000
        except Exception:
            rate=int(sd.query_devices(dev,"input")["default_samplerate"]);s=sd.InputStream(samplerate=rate,channels=1,dtype="float32",device=dev,callback=callback);s.start();return s,rate
    def mic_test(self,k):
        if self.stream or self.record_mode or getattr(self,"mic_testing",False):return self.show_status(k,"Stop active recording or microphone test first.")
        self.mic_testing=True
        device=getattr(self,k+"dev").currentData()
        def task():
            rate=int(sd.query_devices(device,"input")["default_samplerate"])
            data=sd.rec(rate*2,samplerate=rate,channels=1,device=device,dtype="float32");sd.wait()
            peak=float(np.sqrt(np.mean(data**2)))
            return (k,peak)
        self.show_status(k,"Speak for two seconds.");self.run("mictest",task)
    def start(self,k,hot=False):
        if self.record_mode or getattr(self,"mic_testing",False):return self.show_status(k,"Another audio operation is active.")
        m=self.whisper.text().strip()
        if not Path(m).is_file():return self.show_status(k,"Choose or download a Whisper model in Settings.")
        src=getattr(self,k+"src").currentText();dst=getattr(self,k+"dst").currentText()
        try:ai=self.ai() if k=="live" and src!=dst else None
        except Exception as e:return self.show_status(k,str(e))
        self.record_mode=k;self.session=(m,src,dst,ai,self.gloss.toPlainText());self.buffers=[];self.pending=0;self.live_errors=0;self.paste_pending=hot and self.auto.isChecked() and k=="voice"
        while not self.audio_queue.empty():self.audio_queue.get_nowait()
        def callback(indata,frames,clock,status):
            self.audio_queue.put(np.array(indata[:,0],copy=True))
        try:self.stream,self.rate=self.open_stream(k,callback)
        except Exception as e:self.record_mode=None;return self.show_status(k,"Microphone failed: "+str(e))
        getattr(self,k+"start").setEnabled(False);getattr(self,k+"stop").setEnabled(True)
        self.show_status(k,"Recording. Speak naturally; click Stop & finish.")
    def flush(self):
        if not self.buffers or not self.record_mode:return
        pcm=np.concatenate(self.buffers);self.buffers=[]
        if self.rate!=16000:
            n=int(len(pcm)*16000/self.rate);pcm=np.interp(np.arange(n)*self.rate/16000,np.arange(len(pcm)),pcm).astype(np.float32)
        m,src,dst,ai,gloss=self.session;k=self.record_mode;self.pending+=1
        self.live_q.put((k,pcm,m,src,dst,ai,gloss))
        if not self.live_active:self.live_active=True;self.next_segment()
    def next_segment(self):
        if self.live_q.empty():self.live_active=False;return
        k,pcm,m,src,dst,ai,gloss=self.live_q.get()
        def task():
            t=recognize(pcm,m,LANGS[src])
            try:out=translate(ai,t,src,dst,gloss) if k=="live" and ai and t else t
            except Exception as e:return (k,t,"[Translation failed: "+str(e)+"]")
            return k,t,out
        self.run("segment",task)
    def poll(self):
        if not self.record_mode:return
        while not self.audio_queue.empty():
            x=self.audio_queue.get_nowait();self.buffers.append(x);self.level(self.record_mode,float(np.sqrt(np.mean(x**2))))
        if self.stream and sum(len(a) for a in self.buffers)>=self.rate*(8 if self.record_mode=="live" else 24):self.flush()
    def level(self,k,x):getattr(self,k+"meter").setValue(min(100,int(x*800)))
    def stop(self):
        if not self.stream:return
        k=self.record_mode
        try:self.stream.stop();self.stream.close()
        finally:self.stream=None
        self.poll();self.flush();getattr(self,k+"stop").setEnabled(False);self.show_status(k,"Finishing transcription…")
        if not self.pending:self.finish()
    def finish(self):
        k=self.record_mode
        if not k:return
        self.record_mode=None;getattr(self,k+"start").setEnabled(True);getattr(self,k+"stop").setEnabled(False);getattr(self,k+"meter").setValue(0)
        self.show_status(k,"Finished. Review the output." if not self.live_errors else f"Finished with {self.live_errors} failed segments. Review before use.")
        if self.paste_pending and not self.live_errors and self.voiceout.toPlainText().strip():
            try:
                QApplication.clipboard().setText(self.voiceout.toPlainText())
                from pynput.keyboard import Controller,Key
                controller=Controller();modifier=Key.cmd if sys.platform=="darwin" else Key.ctrl
                with controller.pressed(modifier):controller.press("v");controller.release("v")
            except Exception as e:self.show_status(k,"Clipboard copied; automatic paste failed: "+str(e))
        self.paste_pending=False
    def hotkey(self):
        if self.record_mode=="voice" and self.stream:self.stop()
        elif not self.record_mode:
            self.voiceout.clear();self.start("voice",True)
    def enable_hotkey(self):
        try:
            from pynput.keyboard import GlobalHotKeys
            self.disable_hotkey();combo="<cmd>+<shift>+d" if sys.platform=="darwin" else "<ctrl>+<shift>+d"
            self.listener=GlobalHotKeys({combo:lambda:self.ev.hotkey.emit()});self.listener.start();self.show_status("settings","Global shortcut registered. Grant OS accessibility permission if required.")
        except Exception as e:self.show_status("settings","Hotkey failed: "+str(e))
    def disable_hotkey(self):
        if self.listener:self.listener.stop();self.listener=None
    def clear(self,k):
        if self.record_mode:return
        if k=="live":self.liveorig.clear();self.liveout.clear();self.live_rows=[]
        else:self.voiceout.clear()
    def copy(self,k):
        QApplication.clipboard().setText((self.liveout if k=="live" else self.voiceout).toPlainText());self.show_status(k,"Copied to clipboard.")
    def export_speech(self,k):
        if self.record_mode:return self.show_status(k,"Stop recording first.")
        p,_=QFileDialog.getSaveFileName(self,"Export Word",k+".docx","Word (*.docx)")
        if p:
            try:
                if k=="voice":blocks=[{"kind":"paragraph","text":self.voiceout.toPlainText(),"out":None}]
                else:blocks=[{"kind":"cell","text":t,"out":None,"table":("live",i,j)} for i,r in enumerate([("Original","Translation")]+self.live_rows) for j,t in enumerate(r)]
                export_docx(blocks,p);self.show_status(k,"Saved "+p)
            except Exception as e:self.show_status(k,str(e))
    def refine(self):
        if self.record_mode:return
        t=self.voiceout.toPlainText()
        if self.format.currentText()=="Smart cleanup":
            import re
            self.voiceout.setPlainText(re.sub(r"\b(?:um|uh|erm)\b[ ,]*","",t,flags=re.I));return
        if self.format.currentText()=="Professional AI":
            try:c=self.ai();lang=self.voicesrc.currentText();gloss=self.gloss.toPlainText();self.run("refine",lambda:translate(c,t,lang,lang,gloss,True))
            except Exception as e:self.show_status("voice",str(e))
    def speak(self):
        t=self.liveout.toPlainText()
        if not t.strip():return
        try:
            if sys.platform=="darwin":subprocess.Popen(["say",t])
            elif sys.platform=="win32":
                import tempfile
                with tempfile.NamedTemporaryFile("w",encoding="utf-8",suffix=".txt",delete=False) as f:f.write(t);p=f.name
                cmd="$t=Get-Content -Raw -Encoding UTF8 -LiteralPath $args[0]; Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak($t); Remove-Item -LiteralPath $args[0]"
                subprocess.Popen(["powershell","-NoProfile","-Command",cmd,p],creationflags=subprocess.CREATE_NO_WINDOW)
            else:self.show_status("live","Voice playback supported on macOS/Windows.")
        except Exception as e:self.show_status("live",str(e))
    def open_cicada(self):
        try:
            if sys.platform=="darwin":subprocess.Popen(["open","-a","Cicada"])
            elif sys.platform=="win32":
                p,_=QFileDialog.getOpenFileName(self,"Locate installed Cicada executable","","Cicada (*.exe)")
                if p:subprocess.Popen([p])
        except Exception as e:self.show_status("live","Install Cicada separately first: "+str(e))
    def completed(self,k,result):
        err=isinstance(result,Exception)
        if k in ("docscan","doctrans"):
            self.docbusy=False;self.extract_b.setEnabled(True);self.table.setEnabled(True)
            if err:self.show_status("doc",str(result));self.trans_b.setEnabled(bool(self.blocks));return
            if k=="docscan":self.blocks,coverage,self.warnings=result;self.cover.setPlainText("\n".join(coverage+self.warnings));self.trans_b.setEnabled(True);self.show_status("doc",f"{len(self.blocks)} blocks extracted. Review {len(self.warnings)} warnings.")
            else:self.warnings+=result;self.cover.appendPlainText("\n".join(result));self.translated=True;self.trans_b.setEnabled(True);self.export_b.setEnabled(True);self.show_status("doc","Translation complete. Review warnings and export.")
            self.fill_table()
        elif k=="segment":
            self.pending-=1
            if err:self.live_errors+=1;self.show_status(self.record_mode or "voice",str(result))
            else:
                mode,t,out=result
                if t and mode=="voice":self.voiceout.appendPlainText(t)
                if t and mode=="live":self.liveorig.appendPlainText(t);self.liveout.appendPlainText(out);self.live_rows.append((t,out));self.live_errors+=int(out.startswith("[Translation failed:"))
            self.next_segment()
            if self.stream is None and self.pending==0:self.finish()
        elif k=="model":
            if not err:self.whisper.setText(result)
            self.show_status("settings",str(result))
        elif k=="ai":self.show_status("settings",str(result))
        elif k=="refine":
            if err:self.show_status("voice",str(result))
            else:self.voiceout.setPlainText(result)
        elif k=="mictest":
            self.mic_testing=False
            if err:self.show_status("settings","Microphone test failed: "+str(result))
            else:mode,peak=result;self.show_status(mode,"Audio captured." if peak>.002 else "No audible signal. Check OS microphone permission, mute and device.")
    def closeEvent(self,event):
        if self.stream:
            try:self.stream.stop();self.stream.close()
            except Exception:pass
        self.disable_hotkey();event.accept()

if __name__=="__main__":
    app=QApplication(sys.argv);w=App()
    if "--self-test" in sys.argv:
        assert w.tabs.count()==4, "Missing workspace"
        for title in ("Document Translation","Live AI Translation","Voice Dictation","Settings"):
            assert any(w.tabs.tabText(i)==title for i in range(w.tabs.count())), title
        assert Path(whisper_binary()).is_file(), "Native Whisper executable missing"
        w.close();sys.exit(0)
    w.show();sys.exit(app.exec())
