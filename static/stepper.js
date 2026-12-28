// Botones − y + de los campos de cantidad y stock
for (const stepper of document.querySelectorAll(".stepper")) {
    const input = stepper.querySelector("input");
    const botones = stepper.querySelectorAll("button");
    const form = stepper.closest("form");
    const guardar = form.querySelector("[data-save]");
    const comprar = document.getElementById("comprar");
    let espera;

    function actualizar() {
        const numero = Number(input.value);
        botones[0].disabled = numero <= Number(input.min);
        botones[1].disabled = numero >= Number(input.max);
        const cambio = input.value !== input.defaultValue;
        if (guardar) guardar.hidden = !cambio || "auto" in form.dataset;
        if ("auto" in form.dataset) {
            // En el carrito se guarda solo. Mientras tanto no se puede comprar con la cantidad vieja
            clearTimeout(espera);
            comprar.disabled = cambio;
            if (cambio) espera = setTimeout(() => form.requestSubmit(), 700);
        }
    }
    for (const boton of botones) {
        boton.addEventListener("click", () => {
            const numero = Number(input.value) + Number(boton.dataset.step);
            input.value = Math.min(Number(input.max), Math.max(Number(input.min), numero));
            actualizar();
        });
    }
    input.addEventListener("input", actualizar);
    actualizar();
}
