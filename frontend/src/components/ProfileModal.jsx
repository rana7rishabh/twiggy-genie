import { useState } from "react";
import { X } from "lucide-react";
import { api } from "../api";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS = ["veg", "jain", "egg", "nonveg"];
const ALLERGENS = ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"];

export default function ProfileModal({ user, onClose, onSaved }) {
  const [city, setCity] = useState(user.city);
  const [diet, setDiet] = useState(user.diet);
  const [allergens, setAllergens] = useState(user.allergens || []);
  const [budget, setBudget] = useState(user.budget_inr ? String(user.budget_inr) : "");
  const [address, setAddress] = useState(user.delivery_address || "");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");

  const toggleAllergen = (a) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setErr("");
    try {
      const updated = await api.updateProfile({
        city,
        diet,
        allergens,
        budget_inr: budget ? Number(budget) : null,
        clear_budget: !budget,
        delivery_address: address,
      });
      onSaved(updated);
      onClose();
    } catch (e2) {
      setErr(e2.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl w-full max-w-md shadow-xl p-6">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-bold">Profile & Dietary Guardrails</h2>
          <button onClick={onClose} className="p-1.5 rounded-lg hover:bg-slate-100"><X className="w-5 h-5" /></button>
        </div>

        {err && <div className="mb-3 rounded-lg bg-red-50 text-red-700 text-sm px-3 py-2">{err}</div>}

        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-medium text-slate-600">City</label>
              <select value={city} onChange={(e) => setCity(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white">
                {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>
            <div>
              <label className="text-xs font-medium text-slate-600">Diet</label>
              <select value={diet} onChange={(e) => setDiet(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white">
                {DIETS.map((d) => <option key={d} value={d}>{d.toUpperCase()}</option>)}
              </select>
            </div>
          </div>

          <div>
            <label className="text-xs font-medium text-slate-600 block mb-1.5">Allergens</label>
            <div className="flex flex-wrap gap-1.5">
              {ALLERGENS.map((a) => (
                <button
                  type="button"
                  key={a}
                  onClick={() => toggleAllergen(a)}
                  className={`px-2.5 py-1 rounded-full text-xs font-medium border ${
                    allergens.includes(a) ? "bg-red-50 border-red-300 text-red-700" : "bg-white border-slate-200 text-slate-600"
                  }`}
                >
                  {a}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="text-xs font-medium text-slate-600">Saved Budget (₹)</label>
            <input type="number" min={50} value={budget} onChange={(e) => setBudget(e.target.value)} placeholder="Optional" className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm" />
          </div>

          <div>
            <label className="text-xs font-medium text-slate-600">Delivery Address</label>
            <input type="text" value={address} onChange={(e) => setAddress(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm" />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={onClose} className="px-4 py-2 text-sm rounded-xl border border-slate-200">Cancel</button>
            <button type="submit" disabled={saving} className="px-4 py-2 text-sm font-semibold rounded-xl bg-brand-500 text-white hover:bg-brand-600">
              {saving ? "Saving..." : "Save Profile"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
