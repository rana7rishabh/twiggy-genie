import { useEffect, useState } from "react";
import { Bot, Clock, LogOut, MapPin, Search, ShieldAlert, ShoppingBag, Sparkles, Star, User } from "lucide-react";
import { api, getStoredToken, setStoredToken } from "./api";
import AuthPanel from "./components/AuthPanel";
import CartDrawer from "./components/CartDrawer";
import GenieChat from "./components/GenieChat";
import MenuModal from "./components/MenuModal";
import OrdersPanel from "./components/OrdersPanel";
import ProfileModal from "./components/ProfileModal";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune", "all"];
const CUISINES = ["", "South Indian", "North Indian", "Biryani", "Chinese", "Desserts", "Healthy", "Seafood", "Street Food"];

export default function App() {
  const [user, setUser] = useState(null);
  const [booting, setBooting] = useState(true);
  const [tab, setTab] = useState("explore");
  const [restaurants, setRestaurants] = useState([]);
  const [search, setSearch] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [city, setCity] = useState("");
  const [maxEta, setMaxEta] = useState("");
  const [openOnly, setOpenOnly] = useState(true);
  const [selectedRestaurant, setSelectedRestaurant] = useState(null);
  const [cart, setCart] = useState(null);
  const [cartOpen, setCartOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);

  const refreshCart = async () => {
    try {
      setCart(await api.getCart());
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setBooting(false);
      return;
    }
    api
      .me()
      .then((u) => {
        setUser(u);
        setCity(u.city);
        return refreshCart();
      })
      .catch(() => setStoredToken(""))
      .finally(() => setBooting(false));
  }, []);

  useEffect(() => {
    if (!user || tab !== "explore") return;
    api
      .listRestaurants({
        query: search,
        cuisine,
        city: city || user.city,
        max_eta_minutes: maxEta,
        open_only: openOnly,
        limit: 40,
      })
      .then(setRestaurants)
      .catch(() => {});
  }, [user, tab, search, cuisine, city, maxEta, openOnly]);

  const handleLogout = () => {
    setStoredToken("");
    setUser(null);
    setCart(null);
  };

  if (booting) {
    return <div className="min-h-screen flex items-center justify-center text-slate-500 text-sm">Loading Twiggy Genie...</div>;
  }
  if (!user) {
    return <AuthPanel onAuthenticated={(u) => { setUser(u); setCity(u.city); refreshCart(); }} />;
  }

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col">
      <header className="sticky top-0 z-30 bg-white border-b border-slate-200/80">
        <div className="max-w-6xl mx-auto px-4 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-xl bg-brand-500 text-white flex items-center justify-center">
              <Sparkles className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-base font-bold leading-tight">Twiggy Genie</h1>
              <p className="text-[11px] text-slate-500 hidden sm:block">
                {user.city} • {user.diet.toUpperCase()}
                {user.allergens?.length > 0 ? ` • No ${user.allergens.join(", ")}` : ""}
              </p>
            </div>
          </div>

          <nav className="flex items-center gap-1 bg-slate-100 p-1 rounded-xl">
            <button onClick={() => setTab("explore")} className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition ${tab === "explore" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"}`}>
              Explore
            </button>
            <button onClick={() => setTab("genie")} className={`px-3 py-1.5 rounded-lg text-xs font-semibold inline-flex items-center gap-1 transition ${tab === "genie" ? "bg-white text-brand-600 shadow-sm" : "text-slate-600"}`}>
              <Bot className="w-3.5 h-3.5" /> Genie AI
            </button>
            <button onClick={() => setTab("orders")} className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition ${tab === "orders" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"}`}>
              Orders
            </button>
          </nav>

          <div className="flex items-center gap-2">
            <button onClick={() => setProfileOpen(true)} className="p-2 rounded-xl border border-slate-200 hover:bg-slate-50" title="Dietary Profile">
              <User className="w-4 h-4 text-slate-700" />
            </button>
            <button onClick={() => { refreshCart(); setCartOpen(true); }} className="relative px-3 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold inline-flex items-center gap-1.5">
              <ShoppingBag className="w-4 h-4" />
              <span>{cart?.item_count || 0}</span>
            </button>
            <button onClick={handleLogout} className="p-2 rounded-xl border border-slate-200 hover:bg-red-50 hover:text-red-600" title="Sign Out">
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-6xl w-full mx-auto px-4 py-6 flex-1">
        {tab === "explore" && (
          <div className="space-y-5">
            <div className="bg-white rounded-2xl border border-slate-100 p-4 shadow-sm flex flex-wrap gap-3 items-center">
              <div className="relative flex-1 min-w-[200px]">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search restaurants or dishes..."
                  className="w-full pl-9 pr-3 py-2 rounded-xl border border-slate-200 text-sm focus:border-brand-500 focus:outline-none"
                />
              </div>
              <select value={city} onChange={(e) => setCity(e.target.value)} className="rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white">
                {CITIES.map((c) => <option key={c} value={c}>{c === "all" ? "All Cities" : c}</option>)}
              </select>
              <select value={cuisine} onChange={(e) => setCuisine(e.target.value)} className="rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white">
                {CUISINES.map((c) => <option key={c || "all"} value={c}>{c || "All Cuisines"}</option>)}
              </select>
              <input
                type="number"
                value={maxEta}
                onChange={(e) => setMaxEta(e.target.value)}
                placeholder="Max ETA (min)"
                className="w-32 rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
              <label className="text-xs text-slate-600 inline-flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" checked={openOnly} onChange={(e) => setOpenOnly(e.target.checked)} />
                Open only
              </label>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {restaurants.map((r) => (
                <button
                  key={r.id}
                  onClick={() => setSelectedRestaurant(r)}
                  className="text-left bg-white rounded-2xl border border-slate-100 p-5 shadow-sm hover:shadow-md hover:border-brand-200 transition flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <h3 className="font-bold text-slate-900">{r.name}</h3>
                        <p className="text-xs text-slate-500">{r.cuisine} • {r.id}</p>
                      </div>
                      <span className="inline-flex items-center gap-0.5 text-xs font-bold bg-emerald-50 text-emerald-700 px-2 py-0.5 rounded-lg">
                        <Star className="w-3 h-3 fill-emerald-600" /> {r.rating}
                      </span>
                    </div>
                    <p className="text-xs text-slate-600 mt-2.5 line-clamp-2">{r.description}</p>
                    {r.untrusted_content_flagged && (
                      <span className="mt-2 inline-flex items-center gap-1 text-[10px] font-medium bg-amber-50 text-amber-800 border border-amber-200 px-2 py-0.5 rounded-md">
                        <ShieldAlert className="w-3 h-3" /> Sanitized merchant text
                      </span>
                    )}
                  </div>
                  <div className="flex items-center justify-between text-xs text-slate-500 mt-4 pt-3 border-t border-slate-100">
                    <span className="inline-flex items-center gap-1"><MapPin className="w-3.5 h-3.5" /> {r.city}</span>
                    <span className="inline-flex items-center gap-1"><Clock className="w-3.5 h-3.5" /> ~{r.eta_minutes} min</span>
                    <span className={r.is_open ? "text-emerald-600 font-semibold" : "text-red-600 font-semibold"}>
                      {r.is_open ? "Open" : "Closed"}
                    </span>
                  </div>
                </button>
              ))}
            </div>
            {restaurants.length === 0 && (
              <p className="text-sm text-slate-500 text-center py-12">No matching safe restaurants found. Try relaxing your filters.</p>
            )}
          </div>
        )}

        {tab === "genie" && <GenieChat onCartOrOrderChanged={refreshCart} />}
        {tab === "orders" && <OrdersPanel />}
      </main>

      {selectedRestaurant && (
        <MenuModal
          restaurant={selectedRestaurant}
          onClose={() => setSelectedRestaurant(null)}
          onAddedToCart={(updated) => setCart(updated)}
        />
      )}
      {cartOpen && (
        <CartDrawer
          cart={cart}
          onClose={() => setCartOpen(false)}
          onCartChange={setCart}
          onOrderPlaced={() => { refreshCart(); setCartOpen(false); setTab("orders"); }}
        />
      )}
      {profileOpen && (
        <ProfileModal
          user={user}
          onClose={() => setProfileOpen(false)}
          onSaved={(u) => { setUser(u); setCity(u.city); refreshCart(); }}
        />
      )}
    </div>
  );
}
