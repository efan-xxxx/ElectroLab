"""Example extension. It returns the observed maximum, with ties resolved by row order."""


class PeakReadout:
    id = "observed-maximum"

    def run(self, data):
        index = max(range(len(data.y)), key=data.y.__getitem__)
        return {"row_index": index, "x": data.x[index], "y": data.y[index],
                "x_unit": data.mapping.x_unit, "y_unit": data.mapping.y_unit}
