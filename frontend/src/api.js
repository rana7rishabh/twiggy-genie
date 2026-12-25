const API_BASE = import.meta.env.VITE_API_BASE_URL || "/api";

export function getStoredToken() {
  return localStorage.getItem("twiggy_token") || "";
}

export function setStoredToken(token) {
  if (token) localStorage.setItem("twiggy_token", token);
  else localStorage.removeItem("twiggy_token");
}

async function request(path, options = {}) {
  const token = getStoredToken();
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }

  if (!res.ok) {
    const errMsg =
      data?.error?.message ||
      data?.detail ||
      `Request failed (${res.status})`;
    const err = new Error(errMsg);
    err.status = res.status;
    err.code = data?.error?.code || "HTTP_ERROR";
    err.details = data?.error?.details || {};
    throw err;
  }
  return data;
}

export const api = {
  health: () => request("/health"),
  register: (payload) => request("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload) => request("/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  me: () => request("/auth/me"),
  updateProfile: (payload) => request("/auth/me", { method: "PATCH", body: JSON.stringify(payload) }),

  listRestaurants: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
    });
    return request(`/restaurants?${qs.toString()}`);
  },
  getMenu: (restaurantId, params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
    });
    return request(`/restaurants/${restaurantId}/menu?${qs.toString()}`);
  },

  getCart: () => request("/cart"),
  addToCart: (dish_id, quantity = 1, replace_existing_restaurant = false) =>
    request("/cart/items", {
      method: "POST",
      body: JSON.stringify({ dish_id, quantity, replace_existing_restaurant }),
    }),
  updateCartItem: (dishId, quantity) =>
    request(`/cart/items/${dishId}`, {
      method: "PATCH",
      body: JSON.stringify({ quantity }),
    }),
  clearCart: () => request("/cart", { method: "DELETE" }),
  previewOrder: (delivery_address = null) =>
    request("/cart/preview", {
      method: "POST",
      body: JSON.stringify(delivery_address ? { delivery_address } : {}),
    }),

  listOrders: () => request("/orders"),
  placeOrder: (confirmation_id, confirm_high_value = false, notes = null) =>
    request("/orders", {
      method: "POST",
      body: JSON.stringify({ confirmation_id, confirm_high_value, notes }),
    }),
  trackOrder: (orderId) => request(`/orders/${orderId}`),
  cancelOrder: (orderId, reason = "") =>
    request(`/orders/${orderId}/cancel`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  listConversations: () => request("/genie/conversations"),
  getConversation: (id) => request(`/genie/conversations/${id}`),
  chatGenie: (message, conversation_id = null) =>
    request("/genie/chat", {
      method: "POST",
      body: JSON.stringify({ message, conversation_id }),
    }),
};
