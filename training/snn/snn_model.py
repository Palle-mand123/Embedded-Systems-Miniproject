"""Fully connected SNN with leaky integrate-and-fire neurons (Lecture 8), trained directly.

  12 spike lines -> 64 LIF -> 32 LIF -> 5 leaky integrators -> mean membrane = score

One simulation step per input sample. For every neuron and step:

  u = beta * mem + weights * spikes + bias
  spike = u >= 1
  mem = u - spike                      (reset by subtraction)

The output neurons do not spike. Each neuron learns its own beta, so some remember
only the latest movement and others most of the gesture. The spike has no useful
derivative, so training uses the fast-sigmoid surrogate 1 / (1 + slope * |u - 1|)^2.
"""
import torch
from torch import nn

BETA_START = (0.80, 0.98)
BETA_MAX = 0.996


class Spike(torch.autograd.Function):
    @staticmethod
    def forward(ctx, v, slope):
        ctx.save_for_backward(v)
        ctx.slope = slope
        return (v >= 0).to(v.dtype)

    @staticmethod
    def backward(ctx, grad):
        v, = ctx.saved_tensors
        return grad / (1 + ctx.slope * v.abs()) ** 2, None


class Snn(nn.Module):
    def __init__(self, cfg, classes=5, inputs=12):
        super().__init__()
        sizes = [inputs, *cfg["snn"]["hidden"], classes]
        self.slope = cfg["snn"]["surrogate_slope"]
        self.fc = nn.ModuleList([nn.Linear(i, o) for i, o in zip(sizes, sizes[1:])])
        self.beta = nn.ParameterList([nn.Parameter(torch.linspace(*BETA_START, o)) for o in sizes[1:]])

    def forward(self, spikes):
        """spikes: (batch, time, 12). Returns scores and spikes per window for each hidden layer."""
        betas = [b.clamp(0, BETA_MAX) for b in self.beta]
        mem = [spikes.new_zeros(len(spikes), f.out_features) for f in self.fc]
        count = [spikes.new_zeros(len(spikes)) for _ in self.fc[:-1]]
        score = 0
        first = self.fc[0](spikes)
        for t in range(spikes.shape[1]):
            current = first[:, t]
            for i in range(len(self.fc) - 1):
                u = betas[i] * mem[i] + current
                s = Spike.apply(u - 1, self.slope)
                mem[i] = u - s
                count[i] = count[i] + s.sum(1)
                current = self.fc[i + 1](s)
            mem[-1] = betas[-1] * mem[-1] + current
            score = score + mem[-1]
        return score / spikes.shape[1], torch.stack(count, 1)
