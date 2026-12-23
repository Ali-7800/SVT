"""Dashboard of a damped pendulum: two views of its motion next to its plots."""

import numpy as np
import plotly.graph_objects as go
from scipy.integrate import solve_ivp

from svt import Cylinder, Dashboard, Plane, Scene, Sphere

GRAVITY = 9.81  # m/s^2
LENGTH = 2.0  # m
MASS = 1.0  # kg
DAMPING = 0.25  # 1/s
PIVOT = np.array([0, 2.5, 0])

times = np.linspace(0, 12, 361)
solution = solve_ivp(
    lambda t, y: [y[1], -GRAVITY / LENGTH * np.sin(y[0]) - DAMPING * y[1]],
    (times[0], times[-1]),
    [2.0, 0.0],
    t_eval=times,
    rtol=1e-8,
)
angle, angular_velocity = solution.y
kinetic = 0.5 * MASS * (LENGTH * angular_velocity) ** 2
potential = MASS * GRAVITY * LENGTH * (1 - np.cos(angle))


def bob_position(time):
    theta = np.interp(time, times, angle)
    return PIVOT + LENGTH * np.array([np.sin(theta), -np.cos(theta), 0])


def make_scene(camera_location):
    scene = Scene()
    scene.background.color = [0.86, 0.9, 0.95, 0]
    scene.add_camera("main", location=camera_location, angle=45, look_at=[0, 1.6, 0])
    scene.add_light(location=[-6, 12, -10], color=[1, 1, 1])

    ground = Plane("ground", normal=[0, 1, 0], distance=-0.5)
    ground.color = [0.7, 0.72, 0.75]
    rod = Cylinder("rod", PIVOT, bob_position, radius=0.04)
    rod.color = [0.35, 0.35, 0.4]
    bob = Sphere("bob", position=bob_position, radius=0.3)
    bob.color = [0.15, 0.49, 0.88]
    for item in (ground, rod, bob):
        scene.append(item)
    return scene


def make_figure(curves, y_title):
    figure = go.Figure()
    for (name, values), color in zip(curves.items(), ("#257de0", "#f47230")):
        figure.add_scatter(x=times, y=values, name=name, line=dict(color=color))
    figure.update_layout(
        template="plotly_white",
        margin=dict(l=60, r=20, t=30, b=50),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.1),
        xaxis_title="Time (s)",
        yaxis_title=y_title,
    )
    return figure


dashboard = Dashboard("Damped pendulum")
dashboard.add_text(
    r"A pendulum released from $\theta_0 = 2$ rad. Play or scrub either view: the "
    "other view and the markers on the plots follow."
)
dashboard.add_scene(make_scene([0, 2, -9]), times, title="Front view")
dashboard.add_scene(make_scene([-7, 5, -5]), times, title="Side view")
dashboard.add_plot(
    make_figure({"Angle": angle}, "Angle (rad)"), title="Angle", follow_time=True
)
dashboard.add_plot(
    make_figure({"Kinetic": kinetic, "Potential": potential}, "Energy (J)"),
    title="Energy",
    follow_time=True,
)

if __name__ == "__main__":
    dashboard.run()
