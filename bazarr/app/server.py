# coding=utf-8

import signal
import warnings
import logging
import errno
from literals import EXIT_INTERRUPT, EXIT_NORMAL, EXIT_PORT_ALREADY_IN_USE_ERROR
from utilities.central import restart_bazarr, stop_bazarr

from time import sleep

from api import api_bp
from .ui import ui_bp
from .oidc import oidc_bp
from .get_args import args
from .config import settings, base_url
from .database import close_database
from .app import create_app
from .wsgi_server import create_web_server

app = create_app()
app.register_blueprint(api_bp, url_prefix=base_url.rstrip('/') + '/api')
app.register_blueprint(ui_bp, url_prefix=base_url.rstrip('/'))
app.register_blueprint(oidc_bp, url_prefix=base_url.rstrip('/'))


class Server:
    def __init__(self):
        # Mute DeprecationWarning
        warnings.simplefilter("ignore", DeprecationWarning)
        # Mute Insecure HTTPS requests made to Sonarr and Radarr
        warnings.filterwarnings('ignore', message='Unverified HTTPS request')
        # Mute Python3 BrokenPipeError
        warnings.simplefilter("ignore", BrokenPipeError)

        self.server = None
        self.connected = False
        self.address = str(settings.general.ip)
        self.port = int(args.port) if args.port else int(settings.general.port)
        self.interrupted = False

        while not self.connected:
            sleep(0.1)
            self.configure_server()

    def configure_server(self):
        try:
            self.server = create_web_server(app,
                                            host=self.address,
                                            port=self.port)
            self.connected = True
        except OSError as error:
            if error.errno == errno.EADDRNOTAVAIL:
                logging.exception("BAZARR cannot bind to specified IP, trying with 0.0.0.0")
                self.address = '0.0.0.0'
                self.connected = False
                super(Server, self).__init__()
            elif error.errno == errno.EADDRINUSE:
                if self.port != '6767':
                    logging.exception("BAZARR cannot bind to specified TCP port, trying with default (6767)")
                    self.port = '6767'
                    self.connected = False
                    super(Server, self).__init__()
                else:
                    logging.exception("BAZARR cannot bind to default TCP port (6767) because it's already in use, "
                                      "exiting...")
                    self.shutdown(EXIT_PORT_ALREADY_IN_USE_ERROR)
            elif error.errno in [errno.ENOLINK, errno.EAFNOSUPPORT]:
                logging.exception("BAZARR cannot bind to IPv6 (*), trying with 0.0.0.0")
                self.address = '0.0.0.0'
                self.connected = False
                super(Server, self).__init__()
            else:
                logging.exception("BAZARR cannot start because of unhandled exception.")
                self.shutdown()

    def interrupt_handler(self, signum, frame):
        # print('Server signal interrupt handler called with signal', signum)
        if not self.interrupted:
            # ignore user hammering Ctrl-C; we heard you the first time!
            self.interrupted = True
            self.shutdown(EXIT_INTERRUPT)

    def start(self):
        self.server.print_listen("BAZARR is started and waiting for requests on: http://{}:{}")
        signal.signal(signal.SIGINT, self.interrupt_handler)
        try:
            self.server.run()
        except (KeyboardInterrupt, SystemExit):
            self.shutdown()
        except OSError as error:
            if error.errno == 9:
                # deal with "OSError: [Errno 9] Bad file descriptor" by closing webserver again.
                self.server.close()
            else:
                pass
        except Exception:
            pass

    def close_all(self) -> None:
        """
        Close the database and the webserver before the process exits.

        Each step is guarded so a failure never prevents the caller from exiting or restarting. Closing the database
        can raise ``IllegalStateChangeError`` when another thread is in the middle of a query, since
        ``close_all_sessions()`` also closes sessions owned by other threads.

        :return: None
        """
        print("Closing database...")
        try:
            close_database()
        except Exception:
            logging.exception("BAZARR unable to close the database cleanly, continuing anyway.")
        if self.server:
            print("Closing webserver...")
            try:
                self.server.close()
            except Exception:
                logging.exception("BAZARR unable to close the webserver cleanly, continuing anyway.")

    def shutdown(self, status: int = EXIT_NORMAL) -> None:
        """
        Close resources and stop Bazarr with the given exit status, even if closing resources fails.

        :param status: Exit status code passed to ``stop_bazarr``.
        :return: None; the process is terminated.
        """
        try:
            self.close_all()
        finally:
            stop_bazarr(status)

    def restart(self) -> None:
        """
        Close resources and restart Bazarr, even if closing resources fails.

        :return: None; the process is terminated and restarted by the launcher.
        """
        try:
            self.close_all()
        finally:
            restart_bazarr()


webserver = Server()
