"""Matplotlib palette and typography shared with the original section 2.1 figures."""
import matplotlib.pyplot as plt
from matplotlib import font_manager
CORAL = "#ff6b6b"
TEAL = "#4ecdc4"
PURPLE = "#8b5cf6"
INK = "#111827"
GREY = "#667085"
GRID = "#d9dee7"
DISPLAY_CLIENT = {"AgaveBam": "AgaveBAM"}

def style():
    available = {font.name for font in font_manager.fontManager.ttflist}
    preferred = ["Comic Sans MS", "Apple SD Gothic Neo", "DejaVu Sans"]
    plt.rcParams.update({
        "font.family": [name for name in preferred if name in available] or ["DejaVu Sans"],
        "axes.edgecolor": "#b8bec8", "axes.labelcolor": INK,
        "xtick.color": INK, "ytick.color": INK,
        "figure.facecolor": "white", "axes.facecolor": "white",
    })

def add_title(fig, title, subtitle):
    fig.suptitle(title, fontsize=21, fontweight="bold", y=.995)
    fig.text(.5, .945 if fig.get_figheight() >= 9 else .925, subtitle,
             ha="center", fontsize=10, color=GREY)
