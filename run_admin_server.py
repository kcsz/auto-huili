import os

import server


def main():
    os.environ.setdefault("HOST", "127.0.0.1")
    os.environ.setdefault("PORT", "5004")
    server.start_server()


if __name__ == "__main__":
    main()
