"""The installer pages, in the order Back and Next walk them. Each one is a Page (sparkinstall/app.py)
in its own module. The pages are GTK widgets, so build() makes them once a display is open."""


def build():
    """(pages, failed): the pages in order, and the Failed page."""
    from .account import Account
    from .disk import DiskPage
    from .done import Done
    from .failed import Failed
    from .keyboard import Keyboard
    from .look import LookPage
    from .progress import Progress
    from .review import Review
    from .timezone import Timezone
    from .welcome import Welcome
    disk, done = DiskPage(), Done()
    progress = Progress(done)
    review = Review(disk, progress)
    pages = [Welcome(), Keyboard(), Timezone(), disk, Account(), LookPage(), review, progress, done]
    return pages, Failed()
