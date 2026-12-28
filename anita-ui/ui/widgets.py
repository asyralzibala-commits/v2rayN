import customtkinter as ctk

from ui.theme import BG_DARK, BORDER_GOLD_MUTED, BORDER_SUBTLE, TEXT_DARK


def attach_focus_ring(entry, normal_color: str = BORDER_SUBTLE, focus_color: str = BORDER_GOLD_MUTED):
    """Adds a subtle gold focus border highlight to a CTkEntry without replacing existing bindings."""
    def _on_focus_in(_event=None):
        try:
            entry.configure(border_color=focus_color)
        except Exception:
            pass

    def _on_focus_out(_event=None):
        try:
            entry.configure(border_color=normal_color)
        except Exception:
            pass

    targets = [entry]
    inner = getattr(entry, "_entry", None)
    if inner is not None:
        targets.append(inner)
    for w in targets:
        try:
            w.bind("<FocusIn>", _on_focus_in, add="+")
            w.bind("<FocusOut>", _on_focus_out, add="+")
        except Exception:
            pass


class ExpressiveShapeButton(ctk.CTkFrame):
    """Clickable Material 3 Expressive shape button built on CTkLabel (supports compound='center')."""

    def __init__(
        self,
        master,
        text: str,
        image,
        hover_image=None,
        width: int = 200,
        height: int = 64,
        text_color: str = TEXT_DARK,
        font=None,
        command=None,
        bg_color: str = BG_DARK,
        **kwargs,
    ):
        super().__init__(master, width=width, height=height, fg_color=bg_color, corner_radius=0, **kwargs)
        self.pack_propagate(False)
        self._normal_image = image
        self._hover_image = hover_image if hover_image is not None else image
        self._command = command
        self._is_hovered = False
        self._animating = False

        self._lbl = ctk.CTkLabel(
            self,
            text=text,
            image=self._normal_image,
            compound="center",
            width=width,
            height=height,
            fg_color=bg_color,
            text_color=text_color,
            font=font,
            cursor="hand2",
        )
        self._lbl.pack(fill="both", expand=True)

        targets = [self, self._lbl]
        if hasattr(self._lbl, "_label"):
            targets.append(self._lbl._label)
        for widget in targets:
            widget.bind("<Button-1>", self._on_click)
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

    def _on_click(self, _event=None):
        if self._command:
            self._command()

    def _on_enter(self, _event=None):
        self._is_hovered = True
        if not self._animating and self._hover_image is not None:
            self._lbl.configure(image=self._hover_image)

    def _on_leave(self, _event=None):
        self._is_hovered = False
        if not self._animating and self._normal_image is not None:
            self._lbl.configure(image=self._normal_image)

    def configure_button(self, text=None, image=None, hover_image=None, text_color=None):
        if image is not None:
            self._normal_image = image
        if hover_image is not None:
            self._hover_image = hover_image
        lbl_kwargs = {}
        if text is not None:
            lbl_kwargs["text"] = text
        if text_color is not None:
            lbl_kwargs["text_color"] = text_color
        if (image is not None or hover_image is not None) and not self._animating:
            lbl_kwargs["image"] = self._hover_image if self._is_hovered else self._normal_image
        if lbl_kwargs:
            self._lbl.configure(**lbl_kwargs)

    def set_animating(self, active: bool):
        self._animating = bool(active)

    def set_frame_image(self, image):
        """Sets an animation frame image without overwriting hover logic."""
        self._lbl.configure(image=image)
