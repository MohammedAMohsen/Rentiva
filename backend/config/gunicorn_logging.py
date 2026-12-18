from gunicorn.glogging import Logger

MAIL_LINK_PREFIXES = ("/activate/", "/reset-password/", "/confirm-email/")


class AccountSafeLogger(Logger):
    def access(self, resp, req, environ, request_time):
        if environ.get("PATH_INFO", "").startswith(MAIL_LINK_PREFIXES):
            return
        super().access(resp, req, environ, request_time)
