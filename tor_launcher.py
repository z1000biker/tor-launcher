#!/usr/bin/env python3
import os,sys,subprocess,glob,configparser
from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout,QListWidget,QPushButton,QLabel,QMessageBox
from PySide6.QtCore import Qt,QTimer,QLockFile
apps={}
for f in glob.glob("/usr/share/applications/*.desktop")+glob.glob(os.path.expanduser("~/.local/share/applications/*.desktop")):
 c=configparser.ConfigParser(interpolation=None); c.optionxform=str
 try:c.read(f)
 except:continue
 if "Desktop Entry" in c and c["Desktop Entry"].get("Exec") and c["Desktop Entry"].get("Type")=="Application":
  apps[c["Desktop Entry"].get("Name",os.path.basename(f))]=c["Desktop Entry"]["Exec"].split()[0]
class W(QWidget):
 def __init__(self):
  super().__init__();self.setWindowTitle("Tor Launcher");self.resize(500,600);l=QVBoxLayout(self);l.addWidget(QLabel("Drag apps to Tor list, double click to launch via Tor"));self.left=QListWidget();self.right=QListWidget();self.left.addItems(sorted(apps));self.left.setDragEnabled(True);self.right.setAcceptDrops(True);self.right.setDragDropMode(QListWidget.DropOnly);l.addWidget(self.left);l.addWidget(QLabel("Via Tor"));l.addWidget(self.right);self.status=QLabel("Tor status unknown");l.addWidget(self.status);b=QPushButton("Launch selected via Tor");b.clicked.connect(self.launch);l.addWidget(b);t=QPushButton("Test Tor");t.clicked.connect(self.test);l.addWidget(t);s2=QPushButton("Start Tor");s2.clicked.connect(self.start);l.addWidget(s2);s3=QPushButton("Stop Tor");s3.clicked.connect(self.stop);l.addWidget(s3);self.test();self.right.itemDoubleClicked.connect(lambda _:self.launch())
 def start(self):
  self.status.setText("Starting Tor...");subprocess.Popen(["tor","-f",os.path.expanduser("~/.config/tor/torrc")],start_new_session=True);QTimer.singleShot(8000,self.test)
 def stop(self):
  subprocess.Popen(["pkill","-x","tor"]);self.status.setText("Tor stopped")
 def test(self):
  try:
   out=subprocess.check_output(["curl","-s","--socks5-hostname","127.0.0.1:9050","https://check.torproject.org/api/ip"],timeout=15).decode();self.status.setText("Tor works: "+out)
  except Exception as e:self.status.setText("Tor not working: "+str(e))
 def launch(self):
  i=self.right.currentItem() or self.left.currentItem()
  if not i:return
  cmd=apps.get(i.text(),i.text())
  env=dict(os.environ,ALL_PROXY="socks5h://127.0.0.1:9050",all_proxy="socks5h://127.0.0.1:9050")
  args=[cmd,"--proxy-server=socks5://127.0.0.1:9050"] if cmd in ("brave","google-chrome","chromium") else ["torsocks",cmd];subprocess.Popen(args,env=env,start_new_session=True)
app=QApplication(sys.argv);lock=QLockFile("/tmp/tor-launcher.lock");lock.setStaleLockTime(0)
if not lock.tryLock(100):sys.exit(0)
w=W();w.show();sys.exit(app.exec())
