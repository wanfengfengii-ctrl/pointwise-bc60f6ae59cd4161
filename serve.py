from argparse import ArgumentParser
from http.server import ThreadingHTTPServer

from show.http import build_application, make_handler


def ready_handler(application):
    class Handler(make_handler(application)):
        def do_GET(self):
            if self.path != "/ready":
                return super().do_GET()
            body = b"{\"ready\":true}"
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def main():
    parser = ArgumentParser(description="Serve the community caption desk")
    parser.add_argument("--host", choices=("127.0.0.1",), required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--data-dir", required=True)
    args = parser.parse_args()
    application = build_application(args.data_dir)
    with ThreadingHTTPServer((args.host, args.port), ready_handler(application)) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
