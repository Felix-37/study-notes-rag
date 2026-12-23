# Ingeniería de software: patrones de diseño

Un patrón es una solución conocida a un problema que se repite. No es código para copiar, y usarlo donde no hace falta complica el programa.

Strategy encapsula algoritmos intercambiables detrás de una misma interfaz. En el proyecto del curso lo usamos para calcular el costo del envío: hay una estrategia terrestre, una aérea y una marítima, y agregar otra no obliga a tocar las existentes.

Observer permite que un objeto avise a otros cuando cambia, sin conocer sus clases. Si los observadores no se dan de baja, siguen en memoria aunque nadie más los use. Esa fuga se conoce como el problema del oyente olvidado.

State cambia el comportamiento de un objeto según su estado interno. Se parece mucho a Strategy en el diagrama. La diferencia está en la intención: en Strategy el cliente elige el algoritmo, y en State las transiciones ocurren dentro del propio objeto.

Command convierte una petición en un objeto. Así se puede guardar en una cola, registrar o deshacer. En el proyecto, el historial guarda los últimos 25 comandos para la función de deshacer.

Singleton garantiza una sola instancia. El profesor lo desaconseja porque funciona como una variable global: oculta dependencias y dificulta las pruebas. Propone crear el objeto una vez al arrancar y pasarlo como parámetro.

Factory Method deja que las subclases decidan qué clase crear. Adapter convierte una interfaz en otra que el cliente espera, y es útil con bibliotecas que no podemos modificar.

La entrega final exige al menos tres patrones justificados y un diagrama de clases. La sustentación dura 12 minutos por grupo.
