class Placeholder:
    def __init__(self, placeholder_name: str):
        self.placeholder_name = placeholder_name
        self.placed = False
        self.placeholder_value = None

    def __str__(self):
        return f"__{self.placeholder_name}__"
    
    def name(self):
        return self.placeholder_name
    
    def place(self, value):
        self.placeholder_value = value
        self.placed = True

    def value(self):
        if self.placed:
            return self.placeholder_value
        
        raise ValueError(f"Placeholder {self.placeholder_name} not placed")