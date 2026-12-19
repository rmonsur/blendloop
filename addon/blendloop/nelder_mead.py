"""Compact budget-capped Nelder-Mead simplex search (pure Python)."""

from typing import Callable, List, Sequence, Tuple

NM_ALPHA = 1.0
NM_GAMMA = 2.0
NM_RHO = 0.5
NM_SIGMA = 0.5


def nelder_mead(
    x0: Sequence[float],
    f0: float,
    evaluate: Callable[[Sequence[float]], float],
    steps: Sequence[float],
    max_evals: int,
) -> Tuple[List[float], float, int]:
    n = len(x0)
    if n == 0 or max_evals < n + 1:
        return list(x0), f0, 0
    simplex = [list(x0)]
    values = [float(f0)]
    used = 0
    for dim in range(n):
        point = list(x0)
        point[dim] = point[dim] + steps[dim]
        simplex.append(point)
        values.append(float(evaluate(point)))
        used += 1
        if used >= max_evals:
            break
    if len(simplex) < n + 1:
        best = min(range(len(values)), key=lambda k: values[k])
        return simplex[best], values[best], used
    while used < max_evals:
        order = sorted(range(n + 1), key=lambda k: values[k])
        simplex = [simplex[k] for k in order]
        values = [values[k] for k in order]
        centroid = [sum(simplex[i][d] for i in range(n)) / n for d in range(n)]
        worst = simplex[-1]
        reflected = [centroid[d] + NM_ALPHA * (centroid[d] - worst[d]) for d in range(n)]
        f_reflected = float(evaluate(reflected))
        used += 1
        if f_reflected < values[0]:
            if used >= max_evals:
                if f_reflected < values[-1]:
                    simplex[-1], values[-1] = reflected, f_reflected
                break
            expanded = [centroid[d] + NM_GAMMA * (reflected[d] - centroid[d]) for d in range(n)]
            f_expanded = float(evaluate(expanded))
            used += 1
            if f_expanded < f_reflected:
                simplex[-1], values[-1] = expanded, f_expanded
            else:
                simplex[-1], values[-1] = reflected, f_reflected
        elif f_reflected < values[-2]:
            simplex[-1], values[-1] = reflected, f_reflected
        else:
            if used >= max_evals:
                break
            contracted = [centroid[d] + NM_RHO * (worst[d] - centroid[d]) for d in range(n)]
            f_contracted = float(evaluate(contracted))
            used += 1
            if f_contracted < values[-1]:
                simplex[-1], values[-1] = contracted, f_contracted
            else:
                for i in range(1, n + 1):
                    if used >= max_evals:
                        break
                    shrunk = [
                        simplex[0][d] + NM_SIGMA * (simplex[i][d] - simplex[0][d])
                        for d in range(n)
                    ]
                    simplex[i] = shrunk
                    values[i] = float(evaluate(shrunk))
                    used += 1
    best = min(range(len(values)), key=lambda k: values[k])
    return simplex[best], values[best], used
