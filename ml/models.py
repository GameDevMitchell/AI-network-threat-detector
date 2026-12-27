"""PyTorch CPU model definitions shared between training and inference."""

from __future__ import annotations

import torch
import torch.nn as nn


class MLPNet(nn.Module):
    """Supervised binary classifier: input -> 64 -> 32 -> 1 with ReLU and dropout 0.2."""

    def __init__(self, input_dim: int) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(input_dim, 64),
            nn.ReLU(),
            nn.Dropout(p=0.2),
            nn.Linear(64, 32),
            nn.ReLU(),
            nn.Dropout(p=0.2),
            nn.Linear(32, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Return raw logits of shape (N,) for BCEWithLogitsLoss / sigmoid scoring."""
        return self.net(x).squeeze(-1)


class AutoencoderNet(nn.Module):
    """Unsupervised anomaly detector: input -> 32 -> 12 -> 32 -> input with ReLU."""

    def __init__(self, input_dim: int) -> None:
        super().__init__()
        self.encoder = nn.Sequential(
            nn.Linear(input_dim, 32),
            nn.ReLU(),
            nn.Linear(32, 12),
            nn.ReLU(),
        )
        self.decoder = nn.Sequential(
            nn.Linear(12, 32),
            nn.ReLU(),
            nn.Linear(32, input_dim),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Reconstruct the scaled feature vector; MSE gives the anomaly score."""
        return self.decoder(self.encoder(x))
