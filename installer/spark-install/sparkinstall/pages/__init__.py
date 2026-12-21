"""The installer pages, in the order Back and Next walk them. Each one is a Page (sparkinstall/app.py)
in its own module. The pages are GTK widgets, so build() makes them once a display is open."""


def build():
    """(pages, failed): the pages in order, and the Failed page."""
    from .account import Account
    from .failed import Failed
    from .keyboard import Keyboard
    from .look import LookPage
    from .timezone import Timezone
    from .welcome import Welcome
    return [Welcome(), Keyboard(), Timezone(), Account(), LookPage()], Failed()
