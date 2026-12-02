import os
import zipfile
import tempfile
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, TensorDataset


class SparsemaxFunction(torch.autograd.Function):
    """An exact implementation of Sparsemax (Martins & Astudillo, 2016)."""
    @staticmethod
    def forward(ctx, input_tensor, dim=-1):
        ctx.dim = dim
        input_dim = input_tensor.dim()
        if dim != -1 and dim != input_dim - 1:
            input_tensor = input_tensor.transpose(dim, -1)
            
        shape = input_tensor.shape
        input_flat = input_tensor.reshape(-1, shape[-1])
        
        # Sort input descending
        sorted_input, _ = torch.sort(input_flat, descending=True, dim=-1)
        
        # Calculate cumulative sum
        input_cumsum = torch.cumsum(sorted_input, dim=-1)
        k_indices = torch.arange(1, shape[-1] + 1, device=input_tensor.device, dtype=input_tensor.dtype).unsqueeze(0)
        
        # Condition: 1 + k * z_k > cumsum(z_k)
        condition = (1.0 + k_indices * sorted_input) > input_cumsum
        # Find k(z)
        k_z = torch.sum(condition.to(torch.int64), dim=-1, keepdim=True)
        
        # Tau(z) = (cumsum(z)_{k(z)} - 1) / k(z)
        tau_z = (torch.gather(input_cumsum, dim=-1, index=k_z - 1) - 1.0) / k_z.to(input_tensor.dtype)
        
        output_flat = torch.clamp(input_flat - tau_z, min=0.0)
        output = output_flat.reshape(shape)
        
        if dim != -1 and dim != input_dim - 1:
            output = output.transpose(dim, -1)
            
        ctx.save_for_backward(output)
        return output

    @staticmethod
    def backward(ctx, grad_output):
        output, = ctx.saved_tensors
        dim = ctx.dim
        input_dim = output.dim()
        if dim != -1 and dim != input_dim - 1:
            output = output.transpose(dim, -1)
            grad_output = grad_output.transpose(dim, -1)
            
        shape = output.shape
        output_flat = output.reshape(-1, shape[-1])
        grad_flat = grad_output.reshape(-1, shape[-1])
        
        support = (output_flat > 0).to(output.dtype)
        support_count = torch.sum(support, dim=-1, keepdim=True)
        
        sum_grad_support = torch.sum(grad_flat * support, dim=-1, keepdim=True)
        grad_input_flat = support * (grad_flat - sum_grad_support / torch.clamp(support_count, min=1.0))
        grad_input = grad_input_flat.reshape(shape)
        
        if dim != -1 and dim != input_dim - 1:
            grad_input = grad_input.transpose(dim, -1)
            
        return grad_input, None


def sparsemax(input_tensor, dim=-1):
    return SparsemaxFunction.apply(input_tensor, dim)


class GatedLinearUnit(nn.Module):
    def __init__(self, in_features: int, out_features: int):
        super().__init__()
        self.fc = nn.Linear(in_features, out_features * 2, bias=False)
        self.bn = nn.BatchNorm1d(out_features * 2)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = self.fc(x)
        if out.shape[0] > 1:
            out = self.bn(out)
        val, gate = torch.chunk(out, 2, dim=-1)
        return val * torch.sigmoid(gate)


class TabNetBlock(nn.Module):
    def __init__(self, in_features: int, out_features: int):
        super().__init__()
        self.glu = GatedLinearUnit(in_features, out_features)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.glu(x)


class AttentiveTransformer(nn.Module):
    def __init__(self, in_features: int, out_features: int):
        super().__init__()
        self.fc = nn.Linear(in_features, out_features, bias=False)
        self.bn = nn.BatchNorm1d(out_features)

    def forward(self, a_prev: torch.Tensor, prior: torch.Tensor) -> torch.Tensor:
        h = self.fc(a_prev)
        if h.shape[0] > 1:
            h = self.bn(h)
        return sparsemax(h * prior, dim=-1)


class TabNetCore(nn.Module):
    def __init__(
        self,
        input_dim: int,
        output_dim: int,
        n_d: int = 16,
        n_a: int = 16,
        n_steps: int = 3,
        gamma: float = 1.3,
        n_independent: int = 2,
        n_shared: int = 2,
        lambda_sparse: float = 1e-3
    ):
        super().__init__()
        self.input_dim = input_dim
        self.output_dim = output_dim
        self.n_d = n_d
        self.n_a = n_a
        self.n_steps = n_steps
        self.gamma = gamma
        self.lambda_sparse = lambda_sparse
        self.step_dim = n_d + n_a

        # Initial batch norm
        self.initial_bn = nn.BatchNorm1d(input_dim)

        # Shared feature transformer blocks
        self.shared_blocks = nn.ModuleList()
        for i in range(n_shared):
            in_dim = input_dim if i == 0 else self.step_dim
            self.shared_blocks.append(TabNetBlock(in_dim, self.step_dim))

        # Independent feature transformer blocks and attentive transformers per step
        self.step_independent_blocks = nn.ModuleList()
        self.attentive_transformers = nn.ModuleList()

        for step in range(n_steps):
            indep = nn.ModuleList([TabNetBlock(self.step_dim, self.step_dim) for _ in range(n_independent)])
            self.step_independent_blocks.append(indep)
            self.attentive_transformers.append(AttentiveTransformer(n_a, input_dim))

        # Final mapping to classes
        self.final_mapping = nn.Linear(n_d, output_dim, bias=False)

    def forward(self, x: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor, List[torch.Tensor]]:
        batch_size = x.shape[0]
        if batch_size > 1:
            x_norm = self.initial_bn(x)
        else:
            x_norm = x

        prior = torch.ones_like(x_norm)
        M_loss = 0.0
        masks = []
        out_agg = 0.0

        # Step 0 initial feature transform
        feat = x_norm
        for block in self.shared_blocks:
            feat = (block(feat) + feat) * 0.70710678 if feat.shape[-1] == self.step_dim else block(feat)
        for block in self.step_independent_blocks[0]:
            feat = (block(feat) + feat) * 0.70710678

        a_prev = feat[:, self.n_d:]

        for step in range(self.n_steps):
            mask = self.attentive_transformers[step](a_prev, prior)
            masks.append(mask)

            # Sparsity regularization loss: - sum(M * log(M + eps))
            M_loss += -torch.mean(torch.sum(mask * torch.log(mask + 1e-15), dim=-1))

            # Update prior
            prior = prior * (self.gamma - mask)

            # Mask features
            x_masked = mask * x_norm

            # Transform masked features
            step_feat = x_masked
            for block in self.shared_blocks:
                step_feat = (block(step_feat) + step_feat) * 0.70710678 if step_feat.shape[-1] == self.step_dim else block(step_feat)
            for block in self.step_independent_blocks[step]:
                step_feat = (block(step_feat) + step_feat) * 0.70710678

            d_step = F.relu(step_feat[:, :self.n_d])
            a_prev = step_feat[:, self.n_d:]
            out_agg = out_agg + d_step

        logits = self.final_mapping(out_agg)
        total_m_loss = self.lambda_sparse * M_loss
        return logits, total_m_loss, masks


class TabNetClassifier:
    """TabNetClassifier interface fully compatible with pytorch-tabnet."""
    def __init__(
        self,
        n_d: int = 16,
        n_a: int = 16,
        n_steps: int = 3,
        gamma: float = 1.3,
        n_independent: int = 2,
        n_shared: int = 2,
        lambda_sparse: float = 1e-3,
        mask_type: str = "sparsemax",
        optimizer_fn: Any = torch.optim.Adam,
        optimizer_params: Optional[Dict[str, Any]] = None,
        scheduler_fn: Any = torch.optim.lr_scheduler.StepLR,
        scheduler_params: Optional[Dict[str, Any]] = None,
        seed: int = 42,
        verbose: int = 0
    ):
        self.n_d = n_d
        self.n_a = n_a
        self.n_steps = n_steps
        self.gamma = gamma
        self.n_independent = n_independent
        self.n_shared = n_shared
        self.lambda_sparse = lambda_sparse
        self.mask_type = mask_type
        self.optimizer_fn = optimizer_fn
        self.optimizer_params = optimizer_params or {"lr": 2e-2}
        self.scheduler_fn = scheduler_fn
        self.scheduler_params = scheduler_params or {"step_size": 50, "gamma": 0.9}
        self.seed = seed
        self.verbose = verbose

        self.device = torch.device("cpu")
        self.network: Optional[TabNetCore] = None
        self.history: Dict[str, List[float]] = {"loss": [], "val_accuracy": []}
        self.feature_importances_: Optional[np.ndarray] = None
        self.classes_: Optional[np.ndarray] = None
        self.input_dim: Optional[int] = None
        self.output_dim: Optional[int] = None

    def fit(
        self,
        X_train: np.ndarray,
        y_train: np.ndarray,
        eval_set: Optional[List[Tuple[np.ndarray, np.ndarray]]] = None,
        eval_name: Optional[List[str]] = None,
        eval_metric: Optional[List[str]] = None,
        max_epochs: int = 200,
        patience: int = 30,
        batch_size: int = 32,
        virtual_batch_size: int = 16,
        drop_last: bool = False
    ):
        torch.manual_seed(self.seed)
        np.random.seed(self.seed)

        self.input_dim = X_train.shape[1]
        self.classes_ = np.unique(y_train)
        self.output_dim = len(self.classes_)

        self.network = TabNetCore(
            input_dim=self.input_dim,
            output_dim=self.output_dim,
            n_d=self.n_d,
            n_a=self.n_a,
            n_steps=self.n_steps,
            gamma=self.gamma,
            n_independent=self.n_independent,
            n_shared=self.n_shared,
            lambda_sparse=self.lambda_sparse
        ).to(self.device)

        optimizer = self.optimizer_fn(self.network.parameters(), **self.optimizer_params)
        scheduler = self.scheduler_fn(optimizer, **self.scheduler_params) if self.scheduler_fn else None

        train_dataset = TensorDataset(
            torch.tensor(X_train, dtype=torch.float32),
            torch.tensor(y_train, dtype=torch.int64)
        )
        train_loader = DataLoader(
            train_dataset,
            batch_size=batch_size,
            shuffle=True,
            drop_last=drop_last
        )

        has_eval = eval_set is not None and len(eval_set) > 0
        if has_eval:
            X_val, y_val = eval_set[0]
            val_tensor_x = torch.tensor(X_val, dtype=torch.float32)
            val_tensor_y = torch.tensor(y_val, dtype=torch.int64)

        criterion = nn.CrossEntropyLoss()
        best_val_acc = -1.0
        patience_counter = 0
        best_weights = None

        self.history = {"loss": [], "val_accuracy": []}

        for epoch in range(max_epochs):
            self.network.train()
            epoch_losses = []

            for batch_x, batch_y in train_loader:
                batch_x, batch_y = batch_x.to(self.device), batch_y.to(self.device)
                optimizer.zero_grad()
                logits, m_loss, _ = self.network(batch_x)
                loss = criterion(logits, batch_y) + m_loss
                loss.backward()
                optimizer.step()
                epoch_losses.append(loss.item())

            if scheduler:
                scheduler.step()

            avg_loss = float(np.mean(epoch_losses)) if epoch_losses else 0.0
            self.history["loss"].append(avg_loss)

            if has_eval:
                self.network.eval()
                with torch.no_grad():
                    val_logits, _, _ = self.network(val_tensor_x)
                    val_preds = torch.argmax(val_logits, dim=-1)
                    val_acc = float((val_preds == val_tensor_y).float().mean().item())
                self.history["val_accuracy"].append(val_acc)

                if val_acc > best_val_acc:
                    best_val_acc = val_acc
                    patience_counter = 0
                    best_weights = {k: v.cpu().clone() for k, v in self.network.state_dict().items()}
                else:
                    patience_counter += 1
                    if patience_counter >= patience:
                        break
            else:
                self.history["val_accuracy"].append(0.0)

        if best_weights:
            self.network.load_state_dict(best_weights)

        # Compute global feature importance across training set
        self.network.eval()
        with torch.no_grad():
            full_x = torch.tensor(X_train, dtype=torch.float32)
            _, _, masks = self.network(full_x)
            # Sum masks across steps
            total_mask = sum(m.numpy() for m in masks)
            global_importance = np.mean(total_mask, axis=0)
            imp_sum = np.sum(global_importance)
            self.feature_importances_ = (global_importance / imp_sum) if imp_sum > 0 else global_importance

    def predict(self, X: np.ndarray) -> np.ndarray:
        probs = self.predict_proba(X)
        pred_indices = np.argmax(probs, axis=1)
        return self.classes_[pred_indices]

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        self.network.eval()
        with torch.no_grad():
            x_tensor = torch.tensor(X, dtype=torch.float32).to(self.device)
            logits, _, _ = self.network(x_tensor)
            probs = F.softmax(logits, dim=-1).cpu().numpy()
        return probs

    def explain(self, X: np.ndarray) -> Tuple[np.ndarray, Dict[int, np.ndarray]]:
        """Computes local feature importance masks for input X.
        Returns:
          (M_explain, masks_dict)
          where M_explain has shape (N, D) representing aggregated importance.
        """
        self.network.eval()
        with torch.no_grad():
            x_tensor = torch.tensor(X, dtype=torch.float32).to(self.device)
            _, _, masks = self.network(x_tensor)
            
            masks_np = [m.cpu().numpy() for m in masks]
            masks_dict = {i: masks_np[i] for i in range(len(masks_np))}
            
            # Aggregate importance across steps
            M_explain = sum(masks_np)
        return M_explain, masks_dict

    def save_model(self, filepath: str):
        """Saves weights and architecture parameters into a .zip file."""
        if not filepath.endswith(".zip"):
            save_path = filepath + ".zip"
        else:
            save_path = filepath

        meta = {
            "n_d": self.n_d,
            "n_a": self.n_a,
            "n_steps": self.n_steps,
            "gamma": self.gamma,
            "n_independent": self.n_independent,
            "n_shared": self.n_shared,
            "lambda_sparse": self.lambda_sparse,
            "mask_type": self.mask_type,
            "input_dim": self.input_dim,
            "output_dim": self.output_dim,
            "classes": [int(c) for c in self.classes_],
            "feature_importances": [float(x) for x in self.feature_importances_] if self.feature_importances_ is not None else [],
            "history": self.history
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            meta_file = tmp_path / "model_params.json"
            weights_file = tmp_path / "network.pt"

            with open(meta_file, "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=2)

            torch.save(self.network.state_dict(), weights_file)

            with zipfile.ZipFile(save_path, "w", zipfile.ZIP_DEFLATED) as zipf:
                zipf.write(meta_file, arcname="model_params.json")
                zipf.write(weights_file, arcname="network.pt")

    def load_model(self, filepath: str):
        """Loads weights and parameters from a .zip file."""
        if not filepath.endswith(".zip"):
            load_path = filepath + ".zip"
        else:
            load_path = filepath

        with tempfile.TemporaryDirectory() as tmp_dir:
            with zipfile.ZipFile(load_path, "r") as zipf:
                zipf.extractall(tmp_dir)

            tmp_path = Path(tmp_dir)
            with open(tmp_path / "model_params.json", "r", encoding="utf-8") as f:
                meta = json.load(f)

            self.n_d = meta["n_d"]
            self.n_a = meta["n_a"]
            self.n_steps = meta["n_steps"]
            self.gamma = meta["gamma"]
            self.n_independent = meta["n_independent"]
            self.n_shared = meta["n_shared"]
            self.lambda_sparse = meta["lambda_sparse"]
            self.input_dim = meta["input_dim"]
            self.output_dim = meta["output_dim"]
            self.classes_ = np.array(meta["classes"])
            self.feature_importances_ = np.array(meta["feature_importances"]) if meta["feature_importances"] else None
            self.history = meta["history"]

            self.network = TabNetCore(
                input_dim=self.input_dim,
                output_dim=self.output_dim,
                n_d=self.n_d,
                n_a=self.n_a,
                n_steps=self.n_steps,
                gamma=self.gamma,
                n_independent=self.n_independent,
                n_shared=self.n_shared,
                lambda_sparse=self.lambda_sparse
            ).to(self.device)

            self.network.load_state_dict(torch.load(tmp_path / "network.pt", map_location=self.device))
            self.network.eval()

