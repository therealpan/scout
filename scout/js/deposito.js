// Ricerche salvate in questo browser, separate per account. Il server non le conserva.
const aperto = new Promise((ok, no) => {
  const r = indexedDB.open("scout", 1);
  r.onupgradeneeded = () => r.result.createObjectStore("ricerche", { keyPath: "id" });
  r.onsuccess = () => ok(r.result);
  r.onerror = () => no(r.error);
});

async function esegui(modo, azione) {
  const db = await aperto;
  return new Promise((ok, no) => {
    const t = db.transaction("ricerche", modo);
    const r = azione(t.objectStore("ricerche"));
    t.oncomplete = () => ok(r.result);
    t.onerror = () => no(t.error);
  });
}

export const salva = (ricerca) => esegui("readwrite", (d) => d.put(structuredClone(ricerca)));
export const elimina = (id) => esegui("readwrite", (d) => d.delete(id));
export const leggi = (id) => esegui("readonly", (d) => d.get(id));
export async function elenca(utente) {
  const tutte = await esegui("readonly", (d) => d.getAll());
  return tutte.filter((r) => r.utente === utente).sort((a, b) => b.quando - a.quando);
}
