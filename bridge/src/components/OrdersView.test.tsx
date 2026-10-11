import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PinRejected } from "../api/client";
import { bridgeApi, makeQueryClient } from "../api/queries";
import type { OrderStatus } from "../api/types";
import { OrdersView } from "./OrdersView";

afterEach(() => vi.restoreAllMocks());

const issued = (id: string, over: Partial<OrderStatus["order"]> = {}): OrderStatus["order"] => ({
  order_id: id,
  kind: "master_standing",
  title: `Order ${id}`,
  text: `Text of ${id}`,
  valid_on: null,
  supersedes: null,
  issued_by: "m",
  issued_by_name: "Capt. Test",
  issued_by_rank: "master",
  issued_at: "2026-10-07T10:00:00Z",
  sign_hash: "a".repeat(64),
  ...over,
});

const read = { officer_id: "o1", officer_name: "A. Officer", acknowledged_at: "2026-10-07T11:30:00Z", sign_hash: "b".repeat(64) };
const waiting = { officer_id: "o2", officer_name: "B. Officer" };

const orders: OrderStatus[] = [
  { order: issued("new", { supersedes: "old" }), superseded_by: null, acknowledgements: [read], pending: [waiting], fully_acknowledged: false },
  { order: issued("old"), superseded_by: "new", acknowledgements: [], pending: [], fully_acknowledged: false },
];

const show = () => {
  vi.spyOn(bridgeApi, "getOrders").mockResolvedValue(orders);
  vi.spyOn(bridgeApi, "getCrew").mockResolvedValue([
    { user_id: "o1", name: "A. Officer", rank: "second_officer", roles: ["oow"], active: true },
    { user_id: "o2", name: "B. Officer", rank: "third_officer", roles: ["oow"], active: true },
  ]);
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <OrdersView />
    </QueryClientProvider>,
  );
};

describe("OrdersView", () => {
  it("shows the current order with who read it and who did not, and the replaced one apart", async () => {
    show();
    expect(await screen.findByText("Text of new")).toBeTruthy();
    expect(screen.getByText("A. Officer")).toBeTruthy();
    expect(screen.getByText("Not read yet")).toBeTruthy();
    expect(screen.getByText("Replaced orders")).toBeTruthy();
    expect(screen.getAllByText("Text of old")).toHaveLength(1);
  });

  it("offers only officers who have not signed, and shows a refused PIN", async () => {
    show();
    const sign = vi.spyOn(bridgeApi, "acknowledgeOrder").mockRejectedValue(new PinRejected("no", 4));
    fireEvent.click(await screen.findByRole("button", { name: "Read / Okudum" }));
    expect(await screen.findByRole("option", { name: /B\. Officer/ })).toBeTruthy();
    expect(screen.queryByRole("option", { name: /A\. Officer/ })).toBeNull();
    fireEvent.change(screen.getByRole("combobox", { name: "Officer of the watch" }), { target: { value: "o2" } });
    fireEvent.change(screen.getAllByLabelText(/PIN/).at(-1)!, { target: { value: "1234" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Read / Okudum" }).at(-1)!);
    await waitFor(() => expect(sign).toHaveBeenCalledWith({ order_id: "new", officer_id: "o2", pin: "1234" }));
    expect(await screen.findByText(/4 attempts left/)).toBeTruthy();
  });
});
