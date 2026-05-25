from typing import Any, Dict, List

import pandas as pd


class UdaPromptDataset:
    def __init__(
        self,
        file_path: str,
        batch_size: int,
        file_type: str = "csv",
        columns: List[str] = None,
        filters: Dict[str, List[str]] = None,
    ):
        self.file_path = file_path
        self.batch_size = batch_size
        self.file_type = file_type
        self.columns = columns
        self.filters = filters
        self.data = self._load_data()
        self.num_batches = len(self.data) // self.batch_size

    def _load_data(self) -> pd.DataFrame:
        if self.file_type == "csv":
            return pd.read_csv(self.file_path, on_bad_lines="warn")
        elif self.file_type == "json":
            return pd.read_json(self.file_path)
        else:
            raise ValueError(f"Unsupported file type: {self.file_type}")

    def _preprocess(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        if self.columns:
            df = df.filter(items=self.columns)
        if self.filters:
            for column, values in self.filters.items():
                df = df[df[column].isin(values)]
        return df.to_dict(orient="records")

    def get_batch(self, batch_idx: int) -> List[Dict[str, Any]]:
        start_idx = batch_idx * self.batch_size
        end_idx = min((batch_idx + 1) * self.batch_size, len(self.data))
        batch_df = self.data.iloc[start_idx:end_idx]
        return self._preprocess(batch_df)

    def get_columns_list(self) -> List[str]:
        return self.data.columns.tolist()

    def debug_info(self):
        return f"dataloader columns: {self.get_columns_list()}, rows: {self.data.size}, bs: {self.batch_size}, num_batches: {self.num_batches}"

    def __len__(self) -> int:
        return self.num_batches
