"""Undo and redo for the 3D scene. SceneView.undo is a QUndoStack; every step on it is a Change, recorded by step()."""
from contextlib import contextmanager
from copy import deepcopy
from functools import wraps

from PySide6 import QtGui


class Change(QtGui.QUndoCommand):
    """One step: put(state) sets what `before` and `after` are two readings of. It is pushed when the change has
    been made, so the redo the stack runs on a push does nothing."""
    def __init__(self, text, view, put, before, after, tag=None):
        super().__init__(text)
        self.view, self.put, self.before, self.after, self.tag, self.made = view, put, before, after, tag, True

    def id(self):
        return -1 if self.tag is None else 1  # -1: never merged

    def mergeWith(self, other):
        if other.tag != self.tag:
            return False
        self.after = other.after
        return True

    def _set(self, state):
        self.view._muted = True  # what put() calls is not a new step
        try:
            self.put(deepcopy(state))
        finally:
            self.view._muted = False

    def undo(self):
        self._set(self.before)

    def redo(self):
        if self.made:
            self.made = False
        else:
            self._set(self.after)


@contextmanager
def step(view, text, get, put, tag=None):
    """What happens inside is one undo step of `view`: get() reads the state it changes (plain, comparable data),
    put(state) sets it. Steps inside a step are part of it; one that changed nothing is not recorded. Steps with the
    same tag that follow each other merge into one (a slider's drag) until view.settle() ends the gesture."""
    if view._muted:
        yield
        return
    before, view._muted = deepcopy(get()), True
    try:
        yield
    finally:
        view._muted = False
        after = deepcopy(get())
        if after != before:
            view.undo.push(Change(text, view, put, before, after, tag and (tag, view._gesture)))


def tag(*what, **kw):
    """The merge tag of a change of `kw`: only numbers (a slider, a dragged plane) merge; a tick box or a choice made
    twice is two steps."""
    drag = kw and all(isinstance(v, (int, float, tuple, list)) and not isinstance(v, bool) for v in kw.values())
    return (*what, *sorted(kw)) if drag else None


def undoable(text, attr, merge=False):
    """A setter of the view's attribute `attr` as an undo step: undoing calls it with the value from before."""
    def deco(fn):
        @wraps(fn)
        def f(self, *a, **kw):
            with step(self, text, lambda: getattr(self, attr), lambda v: fn(self, v), attr if merge else None):
                return fn(self, *a, **kw)
        return f
    return deco
