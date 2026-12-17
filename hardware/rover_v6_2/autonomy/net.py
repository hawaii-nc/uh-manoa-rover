"""The learned planner: a small picture network. In: the 6 x 6 m map round the rover. Out: a score for each of 22 first moves."""
import torch
import torch.nn as nn


def unpack(a, b):
    """The stored bytes -> 7 layers: blocked, grass, seen, people now, 0.6 s ago, 1.2 s ago, distance from the route."""
    x = torch.stack([(a >> i) & 1 for i in range(6)], 1).float()
    return torch.cat([x, (b.float() / 255)[:, None]], 1)


class Planner(nn.Module):
    def __init__(self, na=22):
        super().__init__()
        f = lambda i, o, s: nn.Sequential(nn.Conv2d(i, o, 3, s, 1), nn.BatchNorm2d(o), nn.ReLU(True))   # noqa: E731
        self.eye = nn.Sequential(f(9, 16, 2), f(16, 32, 2), f(32, 32, 1), f(32, 48, 2), f(48, 32, 1), nn.Flatten())      # 48 -> 24 -> 12 -> 6 cells
        self.head = nn.Sequential(nn.Linear(32 * 36 + 6, 128), nn.ReLU(True), nn.Dropout(0.1), nn.Linear(128, 96), nn.ReLU(True), nn.Linear(96, na))
        g = torch.linspace(-1, 1, 48)
        self.register_buffer("xy", torch.stack(torch.meshgrid(g, g, indexing="ij"))[None])

    def forward(self, pic, num):
        x = torch.cat([pic, self.xy.expand(len(pic), -1, -1, -1)], 1)
        return self.head(torch.cat([self.eye(x), num], 1))
