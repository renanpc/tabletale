import uvicorn
from .app import create_app
from .config import Settings


def main():
    settings = Settings.load()
    app=create_app(settings)
    server=uvicorn.Server(uvicorn.Config(app, host=settings.host, port=settings.port, access_log=False,timeout_graceful_shutdown=15))
    app.state.request_shutdown=lambda:setattr(server,'should_exit',True)
    server.run()


if __name__ == "__main__":
    main()

