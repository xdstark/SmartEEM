from __future__ import annotations

from typing import Dict

import plotly.graph_objects as go
import plotly.express as px
import numpy as np
import pandas as pd

class Visualizer:
    @staticmethod
    def plot_eem_heatmap(df: pd.DataFrame, title: str = None, colormap='Viridis', font_size=14):
        fig = go.Figure(data=go.Contour(
            z=df.values,
            x=df.columns,
            y=df.index,
            colorscale=colormap,
            contours=dict(
                coloring='heatmap',
                showlabels=True,
            ),
            colorbar=dict(title='Intensity'),
        ))
        
        fig.update_layout(
            title=dict(text=title or "EEM Heatmap", font=dict(size=font_size+2)),
            xaxis_title="Excitation (nm)",
            yaxis_title="Emission (nm)",
            font=dict(size=font_size),
            width=700,
            height=600
        )
        return fig

    @staticmethod
    def plot_sfs(sfs_df, title: str = "Synchronous Fluorescence Spectrum", font_size=14):
        """Plot SFS line."""
        fig = px.line(sfs_df, x=sfs_df.index, y='Intensity', title=title)
        fig.update_layout(
            xaxis_title="Excitation (nm)", 
            yaxis_title="Intensity",
            font=dict(size=font_size)
        )
        return fig

    @staticmethod
    def plot_dendrogram(matrix, labels, linkagefun, title="HCA Dendrogram", font_size=14):
        import plotly.figure_factory as ff
        fig = ff.create_dendrogram(matrix, labels=labels, linkagefun=linkagefun)
        fig.update_layout(title=title, width=900, height=500, font=dict(size=font_size))
        return fig

    @staticmethod
    def plot_pca_scores(scores: pd.DataFrame, title="PCA Scores", font_size=14):
        fig = px.scatter(scores.reset_index(names="SampleID"), x="PC1", y="PC2", text="SampleID", title=title)
        fig.update_layout(font=dict(size=font_size))
        return fig

    @staticmethod
    def plot_pca_3d(scores: pd.DataFrame, title="PCA 3D Scores", font_size=14):
        cols = scores.columns.tolist()
        if len(cols) < 3:
            raise ValueError("At least three principal components are required for 3D plotting.")
        fig = px.scatter_3d(
            scores.reset_index(names="SampleID"),
            x=cols[0],
            y=cols[1],
            z=cols[2],
            text="SampleID",
            title=title,
        )
        fig.update_layout(font=dict(size=font_size))
        return fig

    @staticmethod
    def plot_line_matrix(df: pd.DataFrame, title: str, x_title: str, font_size=14):
        fig = px.line(df, title=title)
        fig.update_layout(xaxis_title=x_title, font=dict(size=font_size), legend_title_text="Component")
        return fig

    @staticmethod
    def plot_correlation_matrix(corr_df, title="Correlation Matrix", colormap='RdBu', font_size=14):
        """Plot Correlation Heatmap."""
        fig = go.Figure(data=go.Heatmap(
            z=corr_df.values,
            x=corr_df.columns,
            y=corr_df.index,
            colorscale=colormap,
            zmin=-1, zmax=1
        ))
        fig.update_layout(
            title=dict(text=title, font=dict(size=font_size+2)),
            font=dict(size=font_size),
            width=700, height=700
        )
        return fig

    @staticmethod
    def plot_stern_volmer_fit(result: Dict, title="Stern-Volmer Fit", font_size=14):
        best = result["BestModel"]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=result["Concentration"], y=result["Intensity"], mode="markers", name="Observed"))
        fig.add_trace(go.Scatter(x=result["Concentration"], y=best["Predicted"], mode="lines", name=best["Model"]))
        fig.update_layout(title=title, xaxis_title="[Q]", yaxis_title="Intensity", font=dict(size=font_size))
        return fig

    @staticmethod
    def plot_stern_volmer_residuals(result: Dict, title="Stern-Volmer Residuals", font_size=14):
        best = result["BestModel"]
        fig = go.Figure()
        fig.add_trace(go.Bar(x=result["Concentration"], y=best["Residuals"], name="Residuals"))
        fig.update_layout(title=title, xaxis_title="[Q]", yaxis_title="Residual", font=dict(size=font_size))
        return fig
