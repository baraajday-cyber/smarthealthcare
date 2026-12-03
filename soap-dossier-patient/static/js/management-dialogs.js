(() => {
  const patientDialog = document.querySelector("#patient-dialog");
  const doctorDialog = document.querySelector("#doctor-dialog");
  const archiveDialog = document.querySelector("#archive-dialog");
  const doctorDeleteDialog = document.querySelector("#doctor-delete-dialog");

  document.querySelectorAll("[data-open-dialog]").forEach((button) => {
    button.addEventListener("click", () => {
      const dialog = document.getElementById(button.dataset.openDialog);
      if (!dialog) return;

      if (dialog.id === "doctor-patients-dialog") {
        const groupName = button.dataset.doctorGroup;
        dialog.querySelectorAll("[data-patient-list]").forEach((list) => {
          list.hidden = list.dataset.patientList !== groupName;
        });
        dialog.querySelector("#doctor-patients-title").textContent = groupName;
      } else if (dialog === patientDialog) {
        const form = dialog.querySelector("form");
        const edit = button.dataset.mode === "edit";
        form.reset();
        form.elements.operation.value = edit ? "update" : "create";
        form.elements.id_patient.value = edit ? button.dataset.id : "";
        form.elements.prenom.value = edit ? button.dataset.firstName : "";
        form.elements.nom.value = edit ? button.dataset.lastName : "";
        form.elements.date_naissance.value = edit ? button.dataset.birthday : "";
        form.elements.regime.value = edit ? button.dataset.regime : form.elements.regime.options[0]?.value || "";
        form.elements.statut.value = edit ? button.dataset.status : "ACTIF";
        form.elements.date_fin_validite.value = edit ? button.dataset.validUntil : form.elements.date_fin_validite.defaultValue;
        form.elements.plafond_annuel.value = edit ? button.dataset.ceiling : "3000";
        form.elements.actif.value = edit && button.dataset.active !== "True" && button.dataset.active !== "1" ? "0" : "1";
        dialog.querySelector("#patient-dialog-title").textContent = edit ? "Modifier le patient" : "Nouveau patient";
      } else if (dialog === doctorDialog) {
        const form = dialog.querySelector("form");
        const edit = button.dataset.mode === "edit";
        const restore = button.dataset.mode === "restore";
        form.reset();
        form.elements.operation.value = edit ? "update" : "create";
        form.elements.ancien_nom.value = edit ? button.dataset.name : "";
        form.elements.nom.value = edit || restore ? button.dataset.name : "";
        form.elements.specialite.value = edit || restore ? button.dataset.specialty || "" : "";
        form.elements.telephone.value = edit || restore ? button.dataset.phone || "" : "";
        form.elements.email.value = edit || restore ? button.dataset.email || "" : "";
        dialog.querySelector("#doctor-dialog-title").textContent = edit
          ? "Modifier le médecin"
          : restore ? "Réactiver le médecin" : "Nouveau médecin";
      } else if (dialog === archiveDialog || dialog === doctorDeleteDialog) {
        const form = dialog.querySelector("form");
        form.elements.id_patient && (form.elements.id_patient.value = button.dataset.id || "");
        form.elements.ancien_nom && (form.elements.ancien_nom.value = button.dataset.name || "");
        const name = dialog.querySelector("[data-confirm-name]");
        if (name) name.textContent = button.dataset.name || "";
      }

      dialog.showModal();
    });
  });

  document.querySelectorAll("[data-close-dialog]").forEach((button) => {
    button.addEventListener("click", () => button.closest("dialog")?.close());
  });

  document.querySelectorAll("dialog.app-dialog").forEach((dialog) => {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
  });
})();
