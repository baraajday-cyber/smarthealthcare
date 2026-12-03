const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

const fieldLabels = {
  id: "Référence",
  idPatient: "Patient",
  ecartTaux: "Écart de taux",
  ecartRembourse: "Écart remboursé",
  meilleurePriseEnCharge: "Meilleure prise en charge",
  nomPatient: "Patient",
  patient_id: "Patient",
  name: "Patient",
  doctor: "Médecin",
  appointment_date: "Date",
  appointment_time: "Heure",
  status: "Statut",
  reason: "Motif",
  birth_date: "Date de naissance",
  email: "E-mail",
  phone: "Téléphone",
  address: "Adresse",
  date: "Date",
  medication: "Médicament",
  dosage: "Posologie",
  heart_rate_bpm: "Fréquence cardiaque",
  spo2_percent: "Saturation SpO₂",
  riskLevel: "Niveau de risque",
  department: "Service",
  pathology: "Pathologie",
  priority: "Priorité",
  regime: "Régime",
  rate: "Taux de remboursement",
  category: "Type d’alerte",
  message: "Détail",
  instructions: "Posologie",
  idCnam: "Identifiant CNAM",
  statut: "Statut assurance",
  dateFinValidite: "Valide jusqu’au",
  tauxRemboursement: "Taux de remboursement",
  numeroFeuille: "Référence",
  medecin: "Médecin",
  montantTotal: "Montant total",
  montantRembourse: "Montant remboursé",
  resteACharge: "Reste à charge",
  nombreActes: "Feuilles enregistrées",
  totalRembourse: "Total remboursé",
};

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "content-type": "application/json", ...options.headers },
  });
  const text = await response.text();
  let data;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!response.ok) {
    const detail = data && typeof data === "object" ? data.detail || data.message : data;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail || response.statusText));
  }
  return data;
}

function formValues(form) {
  return Object.fromEntries(new FormData(form).entries());
}

function addMetric(container, label, value, highlight = false) {
  if (value === undefined || value === null || value === "") return;
  const metric = document.createElement("div");
  metric.className = `result-metric${highlight ? " highlight" : ""}`;
  const caption = document.createElement("span");
  caption.textContent = label;
  const content = document.createElement("strong");
  content.textContent = String(value);
  metric.append(caption, content);
  container.append(metric);
}

function addMetrics(container, data, keys, highlightKeys = []) {
  const grid = document.createElement("div");
  grid.className = "result-metrics";
  for (const key of keys) {
    if (key in data) {
      addMetric(grid, fieldLabels[key] || key, data[key], highlightKeys.includes(key));
    }
  }
  if (grid.childElementCount) container.append(grid);
}

function addHeading(container, text) {
  const heading = document.createElement("h3");
  heading.className = "result-heading";
  heading.textContent = text;
  container.append(heading);
}

function addItems(container, items, formatter) {
  const list = document.createElement("div");
  list.className = "result-list";
  for (const item of items) {
    const row = document.createElement("article");
    row.className = "result-item";
    formatter(row, item);
    list.append(row);
  }
  if (!items.length) {
    const empty = document.createElement("p");
    empty.className = "result-empty";
    empty.textContent = "Aucun élément enregistré.";
    list.append(empty);
  }
  container.append(list);
}

function addNamedItem(row, headingText, fields) {
  const heading = document.createElement("strong");
  heading.className = "result-item-title";
  heading.textContent = headingText;
  row.append(heading);
  const grid = document.createElement("div");
  grid.className = "result-item-fields";
  for (const [label, value] of fields) {
    if (value !== undefined && value !== null && value !== "") {
      const field = document.createElement("span");
      field.textContent = `${label} : ${value}`;
      grid.append(field);
    }
  }
  row.append(grid);
}

function renderAppointmentResult(container, data) {
  addHeading(container, data.status === "CONFIRMÉE" ? "Rendez-vous confirmé" : "Rendez-vous enregistré");
  addMetrics(container, data, ["patient_id", "doctor", "appointment_date", "appointment_time", "status"], ["status"]);
}

function renderPatientResult(container, data) {
  addHeading(container, "Profil enregistré");
  addMetrics(container, data, ["id", "name", "birth_date", "email", "phone", "address"]);
}

function renderPrescriptions(container, prescriptions) {
  addHeading(container, "Ordonnances");
  addItems(container, prescriptions, (row, prescription) => {
    addNamedItem(
      row,
      prescription.medication || "Prescription",
      [
        ["Date", prescription.date],
        ["Médecin", prescription.doctor],
        ["Posologie", prescription.dosage],
      ],
    );
  });
}

function renderPatientCard(row, patient) {
  const heading = document.createElement("strong");
  heading.className = "result-item-title";
  heading.textContent = patient.name;
  row.append(heading);
  addMetrics(row, patient, ["id", "department", "pathology", "riskLevel"], ["riskLevel"]);

  if (patient.latestVitals) {
    addHeading(row, "Constantes");
    const vitals = document.createElement("div");
    vitals.className = "result-metrics";
    addMetric(vitals, "Fréquence cardiaque", `${patient.latestVitals.heartRate} bpm`);
    addMetric(vitals, "Saturation SpO₂", `${patient.latestVitals.spo2} %`);
    row.append(vitals);
  }
  if (patient.currentTreatment) {
    addNamedItem(row, "Traitement en cours", [
      ["Médicament", patient.currentTreatment.name],
      ["Posologie", patient.currentTreatment.instructions],
    ]);
  }
  if (patient.recentAlerts?.length) {
    addHeading(row, "Alertes récentes");
    addItems(row, patient.recentAlerts, (alertRow, alert) => {
      addNamedItem(alertRow, `${alert.priority} · ${alert.category}`, [
        ["Détail", alert.message],
        ["Date", alert.createdAt],
      ]);
    });
  }
  if (patient.careHistory?.length) {
    addHeading(row, "Historique des soins");
    addItems(row, patient.careHistory, (eventRow, event) => {
      addNamedItem(eventRow, event.event, [["Date", event.date]]);
    });
  }
}

function renderDashboard(container, patients) {
  container.replaceChildren();
  container.className = "dialog-result visible";
  container.hidden = false;
  addHeading(container, "Dossiers patients");
  addItems(container, patients, renderPatientCard);
}

function renderTelemetry(container, data) {
  const urgent = data.status === "ALERTE_URGENTE_TRAITEE";
  addHeading(container, urgent ? "Alerte urgente traitée" : "Mesure enregistrée");
  const status = document.createElement("p");
  status.className = urgent ? "result-status urgent" : "result-status";
  status.textContent = urgent ? "Prise en charge urgente organisée" : "Aucune alerte critique détectée";
  container.append(status);

  if (data.reading) {
    addMetrics(container, data.reading, ["heart_rate_bpm", "spo2_percent"]);
  }
  if (data.alerts?.length) {
    addHeading(container, "Alertes détectées");
    addItems(container, data.alerts, (row, alert) => {
      addNamedItem(row, `${alert.priority} · ${alert.category}`, [
        ["Détail", alert.message],
        ["Fréquence cardiaque", `${alert.heart_rate_bpm} bpm`],
        ["Saturation SpO₂", `${alert.spo2_percent} %`],
      ]);
    });
  }
  if (data.coverage) {
    addHeading(container, "Couverture");
    addMetrics(container, {
      patient_id: data.coverage.idPatient,
      status: data.coverage.droitsOuverts ? "Droits ouverts" : "Droits fermés",
      regime: data.coverage.regime,
      rate: `${data.coverage.tauxRemboursement} %`,
    }, ["patient_id", "status", "regime", "rate"], ["status"]);
  }
  if (data.appointment) {
    addHeading(container, "Rendez-vous d’urgence");
    addMetrics(container, data.appointment, ["appointment_date", "appointment_time", "doctor", "status", "reason"], ["status"]);
  }
  if (data.patient_dashboard) {
    addHeading(container, "Dossier patient");
    addItems(container, [data.patient_dashboard], renderPatientCard);
  }
}

const money = (value) => `${Number(value).toFixed(2)} DT`;

function soapSheets(value) {
  if (Array.isArray(value)) return value;
  const items = value?.FeuilleDeSoins;
  return Array.isArray(items) ? items : items ? [items] : [];
}

function sheetFields(sheet) {
  return [
    ["Acte", `${sheet.codeActe} · ${sheet.libelleActe}`],
    ["Date", sheet.dateActe],
    ["Médecin", sheet.medecin],
    ["Montant total", money(sheet.montantTotal)],
    ["Remboursé", `${money(sheet.montantRembourse)} · ${sheet.tauxRemboursement} %`],
    ["Reste à charge", money(sheet.resteACharge)],
  ];
}

function renderRights(container, data) {
  addHeading(container, data.droitsOuverts ? "Droits ouverts" : "Droits refusés");
  addMetrics(container, {
    idPatient: data.idPatient, regime: data.regime, statut: data.statut,
    tauxRemboursement: `${data.tauxRemboursement} %`, dateFinValidite: data.dateFinValidite,
  }, ["idPatient", "regime", "statut", "tauxRemboursement", "dateFinValidite"], ["tauxRemboursement"]);
  if (data.motif) {
    const reason = document.createElement("p");
    reason.className = data.droitsOuverts ? "result-status" : "result-status urgent";
    reason.textContent = data.motif;
    container.append(reason);
  }
}

function renderSheet(container, data) {
  addHeading(container, "Feuille de soins émise");
  addMetrics(container, {
    numeroFeuille: data.numeroFeuille, nomPatient: data.nomPatient, medecin: data.medecin,
    montantTotal: money(data.montantTotal),
    montantRembourse: `${money(data.montantRembourse)} · ${data.tauxRemboursement} %`,
    resteACharge: money(data.resteACharge),
  }, ["numeroFeuille", "nomPatient", "medecin", "montantTotal", "montantRembourse", "resteACharge"], ["montantRembourse"]);
}

function renderSoapHistory(container, data) {
  addHeading(container, data.nomComplet || "Historique");
  addMetrics(container, {
    nombreActes: data.nombreActes, totalRembourse: money(data.totalRembourse),
  }, ["nombreActes", "totalRembourse"], ["totalRembourse"]);
  addItems(container, soapSheets(data.feuilles), (row, sheet) => addNamedItem(row, sheet.numeroFeuille, sheetFields(sheet)));
}

function renderComparison(container, data) {
  addHeading(container, "Comparaison des garanties");
  const conclusion = document.createElement("p");
  conclusion.className = "result-status";
  conclusion.textContent = data.conclusion;
  container.append(conclusion);
  addMetrics(container, {
    ecartTaux: `${Math.abs(data.ecartTaux)} points`,
    ecartRembourse: money(Math.abs(data.ecartRembourse)),
    meilleurePriseEnCharge: data.meilleurePriseEnCharge === "EGALITE" ? "Égalité" : data.meilleurePriseEnCharge,
  }, ["ecartTaux", "ecartRembourse", "meilleurePriseEnCharge"], ["meilleurePriseEnCharge"]);
  addItems(container, [data.feuille1, data.feuille2], (row, sheet) => addNamedItem(row, sheet.numeroFeuille, sheetFields(sheet)));
}

function renderResult(container, data, error = false) {
  container.replaceChildren();
  container.className = `dialog-result visible${error ? " error" : ""}`;
  container.hidden = false;
  if (error) {
    addHeading(container, "Une erreur est survenue");
    const message = document.createElement("p");
    message.className = "result-error";
    message.textContent = typeof data === "string" ? data : JSON.stringify(data);
    container.append(message);
    return;
  }
  if (Array.isArray(data)) {
    renderPrescriptions(container, data);
  } else if (data?.status === "SURVEILLANCE_NORMALE" || data?.status === "ALERTE_URGENTE_TRAITEE") {
    renderTelemetry(container, data);
  } else if (data && "droitsOuverts" in data) {
    renderRights(container, data);
  } else if (data && "feuille1" in data) {
    renderComparison(container, data);
  } else if (data && "feuilles" in data) {
    renderSoapHistory(container, data);
  } else if (data && "numeroFeuille" in data) {
    renderSheet(container, data);
  } else if (data && "appointment_date" in data && "appointment_time" in data) {
    renderAppointmentResult(container, data);
  } else if (data && "birth_date" in data) {
    renderPatientResult(container, data);
  } else if (data && "patients" in data) {
    renderDashboard(container, data.patients);
  } else {
    addHeading(container, "Résultat");
    addMetrics(container, data || {}, Object.keys(data || {}));
  }
}

function showOperationResult(form, result, data, error = false) {
  form.hidden = true;
  result.hidden = false;
  renderResult(result, data, error);
  const actions = document.createElement("div");
  actions.className = "dialog-actions result-actions";
  const back = document.createElement("button");
  back.type = "button";
  back.className = "button secondary";
  back.textContent = error ? "Réessayer" : "Nouvelle recherche";
  back.addEventListener("click", () => {
    result.hidden = true;
    result.replaceChildren();
    form.hidden = false;
  });
  actions.append(back);
  result.append(actions);
}

function resetDialog(dialog) {
  const form = dialog.querySelector("form");
  const result = dialog.querySelector(".dialog-result");
  if (result) {
    result.hidden = true;
    result.replaceChildren();
  }
  if (form && result) {
    form.hidden = false;
  }
}

function selectPatients(patients) {
  const selects = $$(".patient-options");
  const selectedIds = selects.map((select) => select.value);
  const options = patients.map((patient) => {
    const option = document.createElement("option");
    option.value = patient.id;
    option.textContent = `${patient.name} (${patient.id})`;
    return option;
  });
  selects.forEach((select, index) => {
    select.replaceChildren(...options.map((option) => option.cloneNode(true)));
    if (patients.some((patient) => patient.id === selectedIds[index])) {
      select.value = selectedIds[index];
    }
  });
  if (patients.length) fillProfile(patients.find((patient) => patient.id === $("#profile-form").elements.patient_id.value) || patients[0]);
}

function fillProfile(patient) {
  const form = $("#profile-form");
  for (const field of ["name", "birth_date", "email", "phone", "address"]) {
    form.elements[field].value = patient[field] || "";
  }
}

async function refreshPatients() {
  const patients = await api("/api/portal/patients");
  selectPatients(patients);
}

async function refreshAppointments() {
  const appointments = await api("/api/portal/appointments");
  const container = $("#appointments-result");
  container.replaceChildren();
  if (!appointments.length) {
    const empty = document.createElement("p");
    empty.className = "result-empty";
    empty.textContent = "Aucun rendez-vous enregistré.";
    container.append(empty);
    return;
  }
  addItems(container, appointments, (row, appointment) => {
    addMetrics(row, appointment, ["patient_id", "doctor", "appointment_date", "appointment_time", "status"], ["status"]);
    const actions = document.createElement("div");
    actions.className = "appointment-actions";
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "small secondary";
    edit.textContent = "Modifier";
    edit.addEventListener("click", () => editAppointment(appointment));
    actions.append(edit);
    if (appointment.status === "CONFIRMÉE") {
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.className = "small secondary";
      cancel.textContent = "Annuler";
      cancel.addEventListener("click", () => changeAppointmentStatus(appointment, "ANNULÉE"));
      actions.append(cancel);
    }
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "small danger";
    remove.textContent = "Supprimer";
    remove.addEventListener("click", () => deleteAppointment(appointment.id));
    actions.append(remove);
    row.append(actions);
  });
}

async function loadDashboard(filters = {}) {
  const params = new URLSearchParams(Object.entries(filters).filter(([, value]) => value));
  const data = await api(`/api/dashboard?${params}`);
  renderDashboard($("#dashboard-results"), data.patients || []);
}

$$("[data-open-dialog]").forEach((button) => {
  button.addEventListener("click", async () => {
    const dialog = $(`#${button.dataset.openDialog}`);
    resetDialog(dialog);
    dialog.showModal();
    if (dialog.id === "appointments-dialog") {
      try { await refreshAppointments(); }
      catch (error) { renderResult($("#appointments-result"), error.message, true); }
    }
    if (dialog.id === "appointment-dialog") {
      refreshSlots().catch((error) => showOperationResult($("#appointment-form"), $("#appointment-result"), error.message, true));
    }
  });
});

$$("[data-close-dialog]").forEach((button) => {
  button.addEventListener("click", () => button.closest("dialog").close());
});

$$("dialog").forEach((dialog) => {
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
});

$("#profile-form").elements.patient_id.addEventListener("change", async (event) => {
  try { fillProfile(await api(`/api/portal/patients/${encodeURIComponent(event.target.value)}`)); }
  catch (error) { showOperationResult($("#profile-form"), $("#profile-result"), error.message, true); }
});

$("#profile-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const values = formValues(event.currentTarget);
  const patientId = values.patient_id;
  delete values.patient_id;
  try {
    const patient = await api(`/api/portal/patients/${encodeURIComponent(patientId)}`, {
      method: "PUT",
      body: JSON.stringify(values),
    });
    showOperationResult($("#profile-form"), $("#profile-result"), patient);
    await refreshPatients();
  } catch (error) {
    showOperationResult($("#profile-form"), $("#profile-result"), error.message, true);
  }
});

function refreshSlotsForForm() {
  refreshSlots().catch((error) => {
    const select = $("#appointment-form").elements.appointment_time;
    select.replaceChildren(new Option(`Erreur : ${error.message}`, ""));
  });
}

$("#appointment-form").elements.appointment_date.addEventListener("change", refreshSlotsForForm);
$("#appointment-form").elements.doctor.addEventListener("change", refreshSlotsForForm);

async function refreshSlots() {
  const form = $("#appointment-form");
  const date = form.elements.appointment_date.value;
  const doctor = form.elements.doctor.value;
  const appointmentId = form.elements.appointment_id.value;
  const select = form.elements.appointment_time;
  if (!date || !doctor) {
    select.replaceChildren(new Option("Choisir une date", ""));
    return;
  }
  const exclude = appointmentId ? `&exclude_appointment_id=${encodeURIComponent(appointmentId)}` : "";
  const slots = await api(
    `/api/portal/slots?appointment_date=${encodeURIComponent(date)}&doctor=${encodeURIComponent(doctor)}${exclude}`,
  );
  select.replaceChildren(...slots.map((slot) => new Option(slot.time, slot.time)));
  if (!slots.length) select.replaceChildren(new Option("Aucun créneau disponible", ""));
}

$("#appointment-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = formValues(form);
  const appointmentId = values.appointment_id;
  delete values.appointment_id;
  try {
    const appointment = await api(
      appointmentId
        ? `/api/portal/appointments/${encodeURIComponent(appointmentId)}`
        : "/api/portal/appointments",
      {
        method: appointmentId ? "PUT" : "POST",
        body: JSON.stringify(values),
      },
    );
    showOperationResult(form, $("#appointment-result"), appointment);
    resetAppointmentForm();
  } catch (error) {
    showOperationResult(form, $("#appointment-result"), error.message, true);
  }
});

function editAppointment(appointment) {
  $("#appointments-dialog").close();
  const form = $("#appointment-form");
  resetDialog($("#appointment-dialog"));
  form.elements.appointment_id.value = appointment.id;
  for (const field of ["patient_id", "doctor", "appointment_date", "reason"]) {
    form.elements[field].value = appointment[field];
  }
  $("#appointment-dialog").showModal();
  refreshSlots()
    .then(() => { form.elements.appointment_time.value = appointment.appointment_time; })
    .catch((error) => showOperationResult(form, $("#appointment-result"), error.message, true));
  form.querySelector('button[type="submit"]').textContent = "Enregistrer";
}

function resetAppointmentForm() {
  const form = $("#appointment-form");
  form.elements.appointment_id.value = "";
  form.querySelector('button[type="submit"]').textContent = "Réserver";
}

async function changeAppointmentStatus(appointment, status) {
  try {
    await api(`/api/portal/appointments/${encodeURIComponent(appointment.id)}`, {
      method: "PUT",
      body: JSON.stringify({ ...appointment, status }),
    });
    await refreshAppointments();
  } catch (error) {
    renderResult($("#appointments-result"), error.message, true);
  }
}

async function deleteAppointment(appointmentId) {
  try {
    await api(`/api/portal/appointments/${encodeURIComponent(appointmentId)}`, { method: "DELETE" });
    await refreshAppointments();
  } catch (error) {
    renderResult($("#appointments-result"), error.message, true);
  }
}

$("#prescriptions-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const patientId = $("#prescription-patient").value;
    const prescriptions = await api(`/api/portal/patients/${encodeURIComponent(patientId)}/prescriptions`);
    showOperationResult($("#prescriptions-form"), $("#prescriptions-result"), prescriptions);
  } catch (error) {
    showOperationResult($("#prescriptions-form"), $("#prescriptions-result"), error.message, true);
  }
});

$("#dashboard-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const result = $("#dashboard-results");
  try {
    await loadDashboard(formValues(form));
    form.hidden = true;
    const actions = document.createElement("div");
    actions.className = "dialog-actions result-actions";
    const back = document.createElement("button");
    back.type = "button";
    back.className = "button secondary";
    back.textContent = "Modifier les filtres";
    back.addEventListener("click", () => {
      result.hidden = true;
      result.replaceChildren();
      form.hidden = false;
    });
    actions.append(back);
    result.append(actions);
  } catch (error) {
    form.hidden = true;
    renderResult(result, error.message, true);
    const actions = document.createElement("div");
    actions.className = "dialog-actions result-actions";
    const back = document.createElement("button");
    back.type = "button";
    back.className = "button secondary";
    back.textContent = "Réessayer";
    back.addEventListener("click", () => {
      result.hidden = true;
      result.replaceChildren();
      form.hidden = false;
    });
    actions.append(back);
    result.append(actions);
  }
});

$("#telemetry-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const values = formValues(event.currentTarget);
  try {
    const result = await api("/api/workflow/alert", {
      method: "POST",
      body: JSON.stringify({
        ...values,
        heart_rate_bpm: Number(values.heart_rate_bpm),
        spo2_percent: Number(values.spo2_percent),
        fall_detected: values.fall_detected === "on",
      }),
    });
    showOperationResult($("#telemetry-form"), $("#telemetry-result"), result);
  } catch (error) {
    showOperationResult($("#telemetry-form"), $("#telemetry-result"), error.message, true);
  }
});

function bindSoapForm(name, request) {
  $(`#${name}-form`).addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    try {
      showOperationResult(form, $(`#${name}-result`), await request(formValues(form)));
    } catch (error) {
      showOperationResult(form, $(`#${name}-result`), error.message, true);
    }
  });
}

const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body) });
bindSoapForm("soap-verify", (v) => post("/api/soap/verify", v));
bindSoapForm("soap-emit", (v) => post("/api/soap/emit", v));
bindSoapForm("soap-history", (v) => api(`/api/soap/history/${encodeURIComponent(v.patient_id)}`));
bindSoapForm("soap-compare", (v) => post("/api/soap/compare", v));

function setToday() {
  const now = new Date();
  const localToday = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const date = $("#appointment-form").elements.appointment_date;
  date.min = localToday;
  date.value = localToday;
  $$(".soap-date").forEach((input) => { input.value = localToday; });
}

async function initialize() {
  setToday();
  try { await refreshPatients(); }
  catch (error) { console.error("Échec du chargement des patients", error); }
}

initialize();
