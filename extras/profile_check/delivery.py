"""Finite, single-artifact transfer on the direct Ethernet link. No disk browsing."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import hashlib
import os
import socket
import subprocess
import re
import time

HOST = os.getenv("PROFILE_HOST", "")
PEER = os.getenv("PROFILE_PEER", "")
NIC = os.getenv("PROFILE_NIC", "")
MAC = os.getenv("PROFILE_VERIFIED_MAC", "").lower()

class Link(HTTPServer):
    def verify_request(self, conn, address):
        conn.settimeout(3)
        return address[0] == self.peer

def server(address, peer, name, data, uri, nic=None):
    if not re.fullmatch(r'[A-Za-z0-9_-]+\.(txt|exe)',name):
        raise ValueError('Unsupported file name')
    class Send(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            if self.path != uri:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type','application/octet-stream')
            self.send_header('Content-Disposition','attachment; filename="'+name+'"')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            if self.command == 'GET':
                self.wfile.write(data)
                self.server.events += 1
        do_HEAD=do_GET
    srv=Link(address, Send, bind_and_activate=False)
    try:
        srv.peer=peer
        srv.events=0
        if nic:
            srv.socket.setsockopt(socket.IPPROTO_IP,25,socket.if_nametoindex(nic))
        srv.server_bind()
        srv.server_activate()
        return srv
    except BaseException:
        srv.server_close()
        raise

def link_ok():
    if not (HOST and PEER and NIC and MAC):
        return False
    route=subprocess.check_output(['/sbin/route','-n','get',PEER],text=True)
    if 'interface: '+NIC not in route:
        return False
    subprocess.run(['/sbin/ping','-n','-b',NIC,'-c','1','-W','800',PEER],stdout=subprocess.DEVNULL,timeout=3)
    arp=subprocess.run(['/usr/sbin/arp','-n',PEER],text=True,capture_output=True)
    return MAC+' on '+NIC in arp.stdout.lower()

def publish(name, data, key, seconds=1200):
    if not link_ok():
        raise SystemExit('Windows 直连地址或网卡与记录不符，停止。')
    uri='/'+key
    with server((HOST,8181),PEER,name,data,uri,NIC) as srv:
        print('仅限直连电脑打开 http://'+HOST+':8181'+uri, name,len(data),hashlib.sha256(data).hexdigest(),flush=True)
        deadline=time.monotonic()+seconds
        srv.timeout=1
        while time.monotonic()<deadline and not srv.events:
            srv.handle_request()
        if srv.events:
            print('已响应 Windows 下载请求。需要在接收端核对文件。',flush=True)
            deadline=time.monotonic()+45
            while time.monotonic()<deadline and srv.events<4:
                srv.handle_request()
        print('本次服务关闭，响应次数',srv.events,flush=True)
        return srv.events
