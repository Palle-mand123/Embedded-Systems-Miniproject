"""Compact 1-D depthwise-separable CNN (the Lecture 7 structure, along time).

  6 x 160 -> conv 5 -> pool 4 -> depthwise 5 + pointwise -> pool 4
          -> depthwise 3 + pointwise -> average 2 -> fully connected -> 5 scores

Batch normalization and ReLU follow every convolution. The last layer sees the
remaining time bins separately instead of one global average, because the order of
the strokes is what separates the shapes.
"""
import torch
from torch import nn


def conv(inputs, outputs, kernel, groups=1):
    return nn.Sequential(nn.Conv1d(inputs, outputs, kernel, padding=kernel // 2, groups=groups, bias=False),
                         nn.BatchNorm1d(outputs), nn.ReLU())


class Cnn(nn.Module):
    def __init__(self, cfg, classes=5, inputs=6):
        super().__init__()
        a, b, c = cfg["cnn"]["channels"]
        steps = cfg["window"] // cfg["decimate"]
        self.layers = nn.ModuleList([
            conv(inputs, a, 5),
            conv(a, a, 5, groups=a), conv(a, b, 1),
            conv(b, b, 3, groups=b), conv(b, c, 1)])
        self.dropout = nn.Dropout(cfg["cnn"]["dropout"])
        self.fc = nn.Linear(c * (steps // 32), classes)

    def forward(self, x):
        """x: (batch, time, channels), normalized. Returns scores and None."""
        x = x.transpose(1, 2)
        x = nn.functional.max_pool1d(self.layers[0](x), 4)
        x = nn.functional.max_pool1d(self.layers[2](self.layers[1](x)), 4)
        x = nn.functional.avg_pool1d(self.layers[4](self.layers[3](x)), 2)
        return self.fc(self.dropout(x.flatten(1))), None
