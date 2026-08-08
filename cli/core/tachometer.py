"""
Tachometer UI Component - Visualizes state-change potential using Rich console elements.
"""
from __future__ import annotations

from rich.panel import Panel
from rich.text import Text

def render_tachometer(potential: float, threshold: float, threshold_multiplier: float = 3.0) -> Panel:
    """
    Renders a colored progress bar tachometer of current state-change potential.
    Green for stable, Yellow when approaching threshold, Red when exceeding critical threshold.
    """
    critical_threshold = threshold * threshold_multiplier
    max_scale = max(5.0, critical_threshold * 1.5)
    
    # Scale to 30 character wide meter
    width = 30
    filled = int(min(1.0, potential / max_scale) * width)
    
    # Determine color
    if potential > critical_threshold:
        color = "bold red"
        status_text = "CRITICAL PHASE SHIFT DETECTED - INSTANTANEOUS TRIGGER FIRED"
    elif potential > threshold:
        color = "yellow"
        status_text = "WARNING - ELEVATED STATE CHANGE VELOCITY"
    else:
        color = "green"
        status_text = "STABLE STATE STATE-CHANGE KINEMATICS"
        
    bar = "[" + "=" * filled + " " * (width - filled) + "]"
    
    # Construct panel text
    text_content = Text()
    text_content.append(f"Potential  ||dV/dt|| : {potential:.4f}\n", style=color)
    text_content.append(f"Threshold     (theta) : {threshold:.4f}\n", style="cyan")
    text_content.append(f"Critical  (3 * theta) : {critical_threshold:.4f}\n", style="magenta")
    text_content.append(f"{bar}\n", style=color)
    text_content.append(f"Status: {status_text}", style=f"bold {color}")
    
    return Panel(
        text_content,
        title="[bold]SENTINEL State-Change Velocity Tachometer[/bold]",
        border_style=color.replace("bold ", "")
    )
