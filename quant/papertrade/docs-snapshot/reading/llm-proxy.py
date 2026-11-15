"""本地 CORS 代理：浏览器从 file:// 页面直连 LLM API 被拦时使用。

用法（PowerShell）：
    $env:LLM_API_KEY = "你的key"
    $env:LLM_UPSTREAM = "https://open.bigmodel.cn/api/paas/v4"   # 可选，默认智谱
    python llm-proxy.py

然后在页面聊天面板的"设置"里把接口地址改为： http://127.0.0.1:8787/v4

设计说明：
- 只转发 /v4/chat/completions 一个端点，向上游附加 Authorization（key 从环境变量读，
  不落盘、不进代码）；
- 加 Access-Control-Allow-Origin: * 响应头，解决 file:// 页面的跨域拦截；
- 仅监听 127.0.0.1，不暴露到局域网。
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

LISTEN_PORT = 8787
UPSTREAM = os.environ.get("LLM_UPSTREAM", "https://open.bigmodel.cn/api/paas/v4").rstrip("/")
API_KEY = os.environ.get("LLM_API_KEY", "")


class Proxy(BaseHTTPRequestHandler):
    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")

    def do_OPTIONS(self) -> None:  # 预检请求直接放行
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_POST(self) -> None:
        if not self.path.endswith("/chat/completions"):
            self.send_error(404, "only /.../chat/completions is proxied")
            return
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        req = urllib.request.Request(
            f"{UPSTREAM}/chat/completions",
            data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                payload, status = resp.read(), resp.status
        except urllib.error.HTTPError as exc:
            payload, status = exc.read(), exc.code
        except urllib.error.URLError as exc:
            payload, status = json.dumps({"error": str(exc)}).encode(), 502
        self.send_response(status)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, fmt: str, *args: object) -> None:  # 安静模式
        pass


if __name__ == "__main__":
    if not API_KEY:
        raise SystemExit("请先设置环境变量 LLM_API_KEY")
    print(f"代理已启动: http://127.0.0.1:{LISTEN_PORT}/v4  ->  {UPSTREAM}")
    HTTPServer(("127.0.0.1", LISTEN_PORT), Proxy).serve_forever()
