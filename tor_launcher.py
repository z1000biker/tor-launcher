#!/usr/bin/env python3
import os,sys,subprocess,glob,configparser
from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout,QListWidget,QPushButton,QLabel
from PySide6.QtCore import QTimer,QLockFile
apps={}
for f in glob.glob("/usr/share/applications/*.desktop")+glob.glob(os.path.expanduser("~/.local/share/applications/*.desktop")):
 c=configparser.ConfigParser(interpolation=None);c.optionxform=str
 try:c.read(f)
 except:continue
 if "Desktop Entry" in c and c["Desktop Entry"].get("Exec") and c["Desktop Entry"].get("Type")=="Application":
  apps[c["Desktop Entry"].get("Name",os.path.basename(f))]=c["Desktop Entry"]["Exec"].split()[0]
class W(QWidget):
 def __init__(self):
  super().__init__();self.setWindowTitle("Tor Launcher");self.resize(500,600);l=QVBoxLayout(self);l.addWidget(QLabel("Drag apps to Tor list"));self.left=QListWidget();self.right=QListWidget();self.left.addItems(sorted(apps));self.left.setDragEnabled(True);self.right.setAcceptDrops(True);l.addWidget(self.left);l.addWidget(QLabel("Via Tor"));l.addWidget(self.right);self.status=QLabel("Tor status unknown");l.addWidget(self.status)
  for text,fn in [("Launch selected via Tor",self.launch),("Test Tor",self.test),("Start Tor",self.start),("Stop Tor",self.stop)]:
   b=QPushButton(text);b.clicked.connect(fn);l.addWidget(b)
  QTimer.singleShot(500,self.test)
 def start(self):
  self.status.setText("Starting Tor...");subprocess.Popen(["tor","-f",os.path.expanduser("~/.config/tor/torrc")],start_new_session=True);QTimer.singleShot(8000,self.test)
 def stop(self):
  subprocess.Popen(["pkill","-x","tor"]);self.status.setText("Tor stopped")
 def test(self):
  try:
   out=subprocess.check_output(["curl","-s","--max-time","15","--socks5-hostname","127.0.0.1:9050","https://check.torproject.org/api/ip"],timeout=20).decode();self.status.setText("Tor works: "+out)
  except Exception as e:self.status.setText("Tor not working")
 def launch(self):
  i=self.right.currentItem() or self.left.currentItem()
  if not i:self.status.setText("Select an app first");return
  cmd=apps.get(i.text(),i.text());self.status.setText("Launching "+i.text()+" via Tor")
  args=[cmd,"--proxy-server=socks5://127.0.0.1:9050","--user-data-dir="+os.path.expanduser("~/.config/tor-launcher-"+cmd)] if cmd in ("brave","google-chrome","chromium") else ["torsocks",cmd]
  subprocess.Popen(args,start_new_session=True)
app=QApplication(sys.argv);lock=QLockFile("/tmp/tor-launcher.lock");lock.setStaleLockTime(0)
if not lock.tryLock(100):sys.exit(0)
w=W();w.show();sys.exit(app.exec())
