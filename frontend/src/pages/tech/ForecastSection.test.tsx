import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ForecastResult } from "./ForecastSection";

describe("прогноз интереса", () => {
  it("показывает исторический период и отсутствие преимущества перед базовым прогнозом", () => {
    render(<ForecastResult forecast={{ status: "available", weeks: 16, mentions: 100,
      share: .01, last_share: .012, target_week: "2024-08-05", data_through: "2024-08-04",
      test_mae: .002, baseline_mae: .001, test_weeks: 4, beats_baseline: false, experimental: true }} />);
    expect(screen.getByText(/не описывает текущий интерес/)).toBeInTheDocument();
    expect(screen.getByText(/не оказался точнее простого варианта/)).toBeInTheDocument();
    expect(screen.getByText(/недостаточно, чтобы построить надёжный диапазон/)).toBeInTheDocument();
  });
  it("объясняет нехватку истории без численного прогноза", () => {
    render(<ForecastResult forecast={{ status: "insufficient_data", weeks: 3, mentions: 9,
      test_weeks: 0, beats_baseline: false, experimental: true }} />);
    expect(screen.getByText(/не меньше 16 полных недель/)).toBeInTheDocument();
    expect(screen.queryByText(/На неделю с/)).toBeNull();
  });
  it("отличает отсутствие расчета от недостатка данных", () => {
    render(<ForecastResult forecast={{ status: "not_computed", weeks: 0, mentions: 0,
      test_weeks: 0, beats_baseline: false, experimental: true }} />);
    expect(screen.getByText("Прогноз ещё не рассчитан.")).toBeInTheDocument();
  });
  it("переводит доли и MAE в масштаб тысячи статей, сохраняя сравнение методов", () => {
    render(<ForecastResult techName="Python" forecast={{ status: "available", weeks: 16, mentions: 681,
      share: .007406965, last_share: .008573513, target_week: "2024-08-05", data_through: "2024-08-04",
      model: "ridge100", test_mae: .00120805, baseline_mae: .00178527, test_weeks: 4, beats_baseline: true, experimental: true }} />);
    expect(screen.getByText(/около 7 из 1 000 статей/)).toBeInTheDocument();
    expect(screen.getByText(/0,74/)).toBeInTheDocument();
    expect(screen.getByText(/0,86/)).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "1,2" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "1,8" })).toBeInTheDocument();
    expect(screen.getByText(/32,3 % меньше/)).toBeInTheDocument();
    expect(screen.getByText(/только 4 недели/)).toBeInTheDocument();
  });
  it("объясняет повтор последнего значения и обрабатывает нулевую ошибку без деления на ноль", () => {
    render(<ForecastResult forecast={{ status: "available", weeks: 16, mentions: 100,
      share: .01, last_share: .01, target_week: "2024-08-05", data_through: "2024-08-04", model: "last",
      test_mae: 0, baseline_mae: 0, test_weeks: 4, beats_baseline: false, experimental: true }} />);
    expect(screen.getByText(/прогноз совпадает с последним наблюдением/)).toBeInTheDocument();
    expect(screen.getByText(/оба способа дали одинаковую ошибку/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/NaN|Infinity/);
  });
  it("не превращает малую положительную долю в ноль", () => {
    render(<ForecastResult forecast={{ status: "available", weeks: 16, mentions: 100,
      share: .000001, target_week: "2024-08-05", data_through: "2024-08-04", test_weeks: 4, beats_baseline: false, experimental: true }} />);
    expect(screen.getByText(/меньше одной из 1 000/)).toBeInTheDocument();
    expect(screen.getByText(/меньше 0,01/)).toBeInTheDocument();
  });
});
