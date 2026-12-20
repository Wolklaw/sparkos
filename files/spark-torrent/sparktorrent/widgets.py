"""The Wolklaw look for Tk: BotWatch's app palette, mono type, sharp corners, and one recurring
fault, the magenta and cyan channels slipping out of register.

Most of it is shared: files/spark-common/shared_widgets.py (vendor.sh copies it in as
shared_widgets.py). What is here is only what this app has of its own."""

import tkinter as tk
from .shared_widgets import (  # noqa: F401
    T, bg_key, follow, style, MONO_FAMILIES, pick_mono, mix, Glitch, GlitchText, WolkButton,
    Segmented, Strip,
    GlitchPanel, Toggle, MarkBase,
)


class Mark(MarkBase):
    """Spark Torrent's mark: an arrow coming down into a tray. Same 32-unit geometry as
    make_icons.py."""

    def shape(self, offset, colour, k, width):
        ox, oy = offset[0] * k, offset[1] * k

        def line(*pts):
            self.create_line(*[p * k + (ox if i % 2 == 0 else oy) for i, p in enumerate(pts)],
                             fill=colour, width=width, capstyle="projecting",
                             joinstyle="miter")
        line(16, 6, 16, 19)
        line(10.5, 13.5, 16, 19, 21.5, 13.5)
        line(7, 19, 7, 25, 25, 25, 25, 19)


def style_tables(root: tk.Misc, font, heading_font, row_height: int) -> None:
    """The ttk styles for the lists and scrollbars, set now and on every palette change."""
    follow(root, lambda: _style_tables(root, font, heading_font, row_height))


def _style_tables(root: tk.Misc, font, heading_font, row_height: int) -> None:
    from tkinter import ttk
    st = ttk.Style(root)
    try:
        st.theme_use('clam')
    except tk.TclError:
        pass
    st.configure("Spark.Treeview", background=T["panel"], fieldbackground=T["panel"],
                    foreground=T["text"], bordercolor=T["line"], lightcolor=T["panel"],
                    darkcolor=T["panel"], rowheight=row_height, font=font, borderwidth=0)
    st.map("Spark.Treeview", background=[("selected", T["hover"])],
              foreground=[("selected", T["accent"])])
    st.configure("Spark.Treeview.Heading", background=T["panel2"], foreground=T["muted"],
                    bordercolor=T["line"], lightcolor=T["panel2"], darkcolor=T["panel2"],
                    font=heading_font, relief="flat", padding=(6, 4))
    st.map("Spark.Treeview.Heading", background=[("active", T["hover"])],
              foreground=[("active", T["text"])])
    st.layout("Spark.Treeview", [("Spark.Treeview.treearea", {"sticky": "nswe"})])
    st.configure("Spark.Vertical.TScrollbar", background=T["panel2"], troughcolor=T["bg"],
                    bordercolor=T["bg"], arrowcolor=T["muted"], lightcolor=T["panel2"],
                    darkcolor=T["panel2"], gripcount=0)
    st.map("Spark.Vertical.TScrollbar", background=[("active", T["line2"])])


def make_table(parent: tk.Misc, columns, show: str = "headings"):
    """A styled Treeview in a frame, with a scrollbar. Returns (frame, tree)."""
    from tkinter import ttk
    frame = style(tk.Frame(parent, padx=1, pady=1), bg='line')
    tree = ttk.Treeview(frame, columns=columns, style="Spark.Treeview", show=show,
                        selectmode="browse")
    bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview,
                        style="Spark.Vertical.TScrollbar")
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)

    def tags():
        tree.tag_configure("muted", foreground=T["muted"])
        tree.tag_configure("good", foreground=T["accent"])
        tree.tag_configure("warn", foreground=T["gold"])
        tree.tag_configure("bad", foreground=T["pink"])
    follow(tree, tags)
    return frame, tree
