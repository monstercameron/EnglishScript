"""Localized diagnostics, Spanish error rendering, and exact source-map remapping."""
from __future__ import annotations

from copy import copy
from dataclasses import dataclass
import re

from ..lexer import CATEGORIES, EnglishError, Line, RULES, chapter_of, correction_under, place
from .base import ControlledLanguageError, line_column


@dataclass(frozen=True)
class ControlledDiagnostic:
    language: str
    line: int | None
    column: int | None
    width: int
    message: str
    hint: str


class ControlledDiagnosticError(ValueError):
    def __init__(self, diagnostic: ControlledDiagnostic, original_error=None):
        self.diagnostic = diagnostic
        self.original_error = original_error
        self.line = diagnostic.line
        self.column = diagnostic.column
        self.width = diagnostic.width
        self.message = diagnostic.message
        self.hint = diagnostic.hint
        super().__init__(format_diagnostic(diagnostic))


def format_diagnostic(diagnostic: ControlledDiagnostic) -> str:
    if diagnostic.language == "es":
        where = "" if diagnostic.line is None else f"Línea {diagnostic.line}, columna {(diagnostic.column or 0) + 1}: "
    else:
        where = "" if diagnostic.line is None else f"Line {diagnostic.line}, column {(diagnostic.column or 0) + 1}: "
    return where + diagnostic.message + (" " + diagnostic.hint if diagnostic.hint else "")


SPANISH_CATEGORIES: dict[str, tuple[str, str]] = {
    "spelling": ("Ortografía", "de ortografía"),
    "punctuation": ("Puntuación", "de puntuación"),
    "capitals": ("Mayúsculas", "de mayúsculas"),
    "grammar": ("Gramática", "de gramática"),
    "vocabulary": ("Vocabulario", "de vocabulario"),
    "meaning": ("Significado", "de significado"),
    "kinds": ("Tipos de valor", "de tipos de valor"),
    "layout": ("Diseño", "de diseño"),
    "borrowed": ("De otro lenguaje", "de otro lenguaje"),
    "style": ("Estilo", "de estilo"),
    "promises": ("Promesas", "de promesas"),
    "privacy": ("Privacidad", "de privacidad"),
    "authority": ("Autoridad", "de autoridad"),
    "evidence": ("Evidencia", "de evidencia"),
    "accessibility": ("Accesibilidad", "de accesibilidad"),
    "policy": ("Política", "de política"),
    "running": ("En ejecución", "en ejecución"),
}

SPANISH_RULES: dict[str, str] = {
    "period": "Toda oración termina con un punto.",
    "colon": "Una oración que abre un bloque termina con dos puntos (:), y su bloque lleva sangría debajo.",
    "no_colon": "Solo una oración que abre un bloque termina con dos puntos: Si, Si no, Para cada, Repita, Mientras, Intente, Para y Cuando.",
    "quotes": "El texto va entre comillas dobles.",
    "fill_in": "Una sustitución va entre llaves dentro de las comillas y contiene un solo valor.",
    "brackets": "Cada paréntesis de apertura tiene su correspondiente paréntesis de cierre.",
    "number_form": "Una coma en un número marca millares: lleva exactamente tres dígitos detrás y el número no empieza por 0 y coma.",
    "marks": "Una oración se forma con palabras, números, texto entre comillas y los signos . , : ( ) + - * / $ %.",
    "question": "Un programa da instrucciones; no hace preguntas.",
    "list_commas": 'Los elementos de una lista se separan con comas, con "y" antes del último.',
    "capital": "Una oración comienza con letra mayúscula.",
    "one_line": "Cada oración va en su propia línea.",
    "empty": "Cada línea contiene una oración completa.",
    "indent": "Las oraciones del mismo bloque se alinean y el bloque lleva más sangría que la oración que lo abre.",
    "tabs": "Use espacios para la sangría, no tabulaciones.",
    "stray_indent": "Solo una oración terminada en dos puntos tiene oraciones con sangría debajo.",
    "empty_block": "Una oración terminada en dos puntos necesita al menos una oración con sangría debajo.",
    "top_level": "Las definiciones se escriben en el nivel superior, nunca dentro de un bloque.",
    "otherwise": '"Si no:" va inmediatamente después de un bloque "Si:", con la misma sangría.',
    "try": 'Un bloque "Intente:" va seguido inmediatamente de "Si eso falla:", con la misma sangría.',
    "shares_first": '"Este capítulo comparte ..." debe ser la primera oración de su archivo.',
    "unknown": "Todo nombre se presenta en una oración anterior antes de usarlo.",
    "unknown_kind": 'Un tipo se describe con "Un ... tiene ..." antes de usarlo.',
    "unknown_property": "Una cosa solo tiene las propiedades descritas para su tipo y las calculadas para él.",
    "unknown_adjective": "Un adjetivo se define para un tipo antes de usarlo.",
    "unknown_verb": 'Un verbo se define con "Para ...:" antes de usarlo.',
    "unknown_variable": 'Una variable se crea con "Sea" antes de usarla.',
    "reserved": "Un nombre nuevo no puede usar una palabra reservada del lenguaje.",
    "names": "Un nombre se compone de letras y no puede ser una palabra reservada.",
    "namespaces": "Un adjetivo no puede compartir nombre con un tipo, una cosa, una variable, un rol o un bucle.",
    "kind_variable": "Dentro de un bloque, una variable o un rol solo puede llevar el nombre de un tipo si guarda una cosa de ese tipo.",
    "kind_names": "Cada tipo tiene su propio nombre y su propio plural, sin compartirlos con otro tipo.",
    "taken": "Cada nombre tiene un único significado: no puede recibir un segundo significado mientras el primero esté visible.",
    "described_once": "Un tipo se describe una sola vez con sus propiedades.",
    "more_properties": "Las propiedades adicionales y valores iniciales van en el archivo que describe el tipo, antes de crear cosas de ese tipo.",
    "types": "Un tipo es número, dinero, texto, fecha, sí o no, lista, conjunto, mapa o un tipo o registro ya descrito.",
    "library": 'Una biblioteca se usa con "Use the <nombre> library." y su nombre es una sola palabra.',
    "chapter": 'Un capítulo se usa con "Use el capítulo <nombre>." o "Use el capítulo <nombre> del libro <libro>.".',
    "shared": "Un archivo solo puede usar sus propios nombres y los compartidos por los capítulos que importa.",
    "share_list": "Un capítulo enumera solo nombres que define en su nivel superior, cada uno con un solo significado.",
    "library_fault": "Las oraciones de una biblioteca deben ser válidas, como las del programa.",
    "verb_first": "Cada oración comienza por su verbo o es una definición.",
    "sentence_form": "Cada clase de oración sigue una forma fija, palabra por palabra.",
    "article": 'Un sustantivo lleva artículo acorde a su género y número: "un", "una", "el" o "la".',
    "a_an": "El artículo debe concordar con el sustantivo siguiente.",
    "is_are": 'Escriba "es" para un sujeto singular y "son" para uno plural.',
    "comparison": 'Una comparación se escribe "es", "no es", "es mayor que", "es menor que", "es al menos" o "es como máximo".',
    "contraction": 'En español, "de el" se contrae a "del" y "a el" se contrae a "al".',
    "linking_word": 'Cada verbo usa su propia palabra de enlace: "Agregue ... a", "Quite ... de", "Fije ... a".',
    "verb_roles": "Un verbo se usa con los roles con los que fue definido, cada uno detrás de su preposición.",
    "number_agreement": 'Un grupo de cosas va en plural y "Para cada" lleva singular.',
    "value_needed": "Un valor es un número, dinero, texto entre comillas, una fecha, sí o no, un nombre o una expresión formada con ellos.",
    "definition_form": "Una definición comienza por su tipo o por su propiedad.",
    "plural_form": "El plural de un tipo se forma regularmente o se declara en el glosario.",
    "kind_form": 'Un tipo se describe como "Un <tipo> tiene un <propiedad> (<tipo>) y un <propiedad> (<tipo>).".',
    "some_plural": "Una propiedad de lista indica su tipo entre paréntesis.",
    "starts_form": "Los valores iniciales se indican con valores constantes, una sola vez.",
    "thing_form": 'Una cosa se crea como "Hay un <tipo> llamado <Nombre> cuyo <propiedad> es <valor>.".',
    "adjective_form": 'Un adjetivo se define como "Un <tipo> puede ser <adjetivo>." o "Un <tipo> es <adjetivo> cuando <condición>.".',
    "property_form": "Una propiedad calculada define su valor para un tipo.",
    "rule_form": 'Una regla se escribe "El <propiedad> de un <tipo> nunca es ..." o "... siempre es ...".',
    "history_rule": "Una regla histórica restringe cómo puede cambiar una propiedad o un adjetivo con el tiempo.",
    "relation": "Una relación describe cómo se vinculan dos cosas mediante una condición.",
    "let_form": 'Una variable se crea como "Sea <nombre> (<tipo>) igual a <valor>.".',
    "ask_form": "Una pregunta al usuario guarda su respuesta en una variable tipada.",
    "file_form": "Escribir en un archivo requiere un texto y un nombre de archivo.",
    "loop_form": 'Un bucle se escribe "Para cada ...:", "Repita <número> veces:" o "Mientras <condición>:".',
    "leaving_form": 'Un bloque o bucle se abandona con "Deténgase.", "Deje de repetir." o "Salte esta ronda.".',
    "fail_form": 'Un fallo propio del programa se lanza con "Falle porque <texto>.".',
    "verb_form": 'Un verbo se define como "Para <verbo> un <nombre> (<tipo>) [preposición un <nombre> (<tipo>)]:".',
    "workout_form": 'Un cálculo se define como "Para calcular el <nombre> (<tipo>) de un <param> (<tipo>):".',
    "reaction_form": 'Una reacción se escribe "Cuando un <tipo> se vuelve <adjetivo>:", "Cuando <Nombre> se vuelve <adjetivo>:" o "Cuando el <propiedad> de un <tipo> cambia:".',
    "use_form": 'Un capítulo se importa con "Use el capítulo <nombre>." o "Use el capítulo <nombre> del libro <libro>.".',
    "shares_form": 'Un capítulo indica qué comparte con "Este capítulo comparte solo <nombre> y <nombre>." o "Este capítulo no comparte nada.".',
    "has_form": "La presencia de una propiedad opcional se comprueba antes de usarla.",
    "new_thing": "Una cosa nueva se crea con la forma de creación admitida.",
    "value_order": "Cuando una expresión puede agruparse de dos formas, use paréntesis para dejar claro el orden.",
    "pronoun": "Un pronombre debe referirse a una única cosa en el ámbito.",
    "the_noun": "Un artículo definido con un tipo requiere exactamente una cosa de ese tipo en el ámbito.",
    "and_or": 'No mezcle "y" con "o" en la misma condición sin paréntesis.',
    "of_link": 'Un enlace con "de" entre dos tipos requiere exactamente una propiedad que los relacione.',
    "maybe_nothing": "Un valor que puede estar vacío debe comprobarse o llevar un valor alternativo antes de usarlo.",
    "nothing_checks": "Solo un valor que puede estar vacío necesita comprobarse contra vacío.",
    "one_loop": '"Deje de repetir." y "Salte esta ronda." requieren exactamente un bucle alrededor.',
    "place": "Algunas oraciones solo tienen sentido dentro de un bloque concreto.",
    "answer_place": '"La respuesta es ..." solo puede aparecer dentro de un bloque "Para calcular ...:".',
    "answer_paths": 'Todos los caminos de un bloque "Para calcular" deben terminar en "La respuesta es ...".',
    "working_out": "Un cálculo solo calcula un valor: no dice texto ni cambia ni elimina cosas del mundo.",
    "changeable": "Solo se puede modificar una variable o una propiedad guardada de una cosa mutable.",
    "rule_reads": "Una regla solo puede depender de valores constantes y de las propiedades guardadas de la propia cosa.",
    "ambiguous_name": "Cada nombre visible debe tener un solo significado para que cada oración se lea de una sola manera.",
    "arith": "La aritmética requiere valores compatibles: dinero con dinero y números con números.",
    "compare_kinds": "Solo pueden compararse valores del mismo tipo, y el orden solo se aplica a números, dinero y fechas.",
    "fit": "Una propiedad, variable, parámetro o respuesta solo admite valores de su tipo declarado.",
    "text_only": "Las operaciones de texto requieren valores de texto.",
    "list": "Una lista guarda valores de un mismo tipo numerados desde 1; no puede decirse ni compararse directamente.",
    "percent": "Un porcentaje se aplica sobre un número o sobre dinero.",
    "props_of": "Solo una cosa o un registro tiene propiedades, y solo una cosa tiene adjetivos.",
    "yes_no_property": "Un hecho de sí o no sobre una cosa se expresa como un adjetivo, no como una propiedad.",
    "say": 'Los valores se muestran con "Diga".',
    "else": '"Si no:" va después de un bloque "Si:".',
    "then": "Una condición termina con dos puntos (:).",
    "return": 'Un cálculo devuelve su valor con "La respuesta es ...".',
    "remove": 'Un elemento se quita de una colección con "Quite ... de ...".',
    "make": 'Una cosa se declara con "Hay un ...".',
    "define": 'Un verbo se define con "Para ...:" y un cálculo con "Para calcular ...:".',
    "variable": 'Una variable se crea con "Sea <nombre> (<tipo>) igual a <valor>.".',
    "set": 'Una variable o propiedad se cambia con "Fije ... a ...".',
    "increase": 'Para cambiar números o dinero use "Fije ... a ...".',
    "ask": "Pedir entradas interactivas no forma parte de esta gramática controlada.",
    "use": 'Un capítulo se importa con "Use el capítulo <nombre>.".',
    "loop": 'Los bucles se escriben "Para cada ...:", "Repita <n> veces:" y "Mientras <condición>:".',
    "block_end": "Un bloque termina donde termina su sangría.",
    "leave": 'Un bucle se abandona con "Deje de repetir." y una ronda se salta con "Salte esta ronda.".',
    "symbols": 'Las condiciones usan "es", "no es", "y" y "o".',
    "call": "Un verbo se usa como oración y un cálculo como expresión.",
    "values": 'Los valores de sí o no son "sí" y "no".',
    "semicolon": "Cada oración va en su propia línea; no use punto y coma.",
    "unused": "Todo lo que el programa define conviene usarlo; lo que nunca se usa puede eliminarse.",
    "endless_kind": "Un tipo cuya propiedad obligatoria es de su propio tipo nunca puede crearse.",
    "unreachable": "Una oración justo después de otra que siempre sale del bloque nunca se ejecuta.",
    "rule_broken": 'Todo cambio que rompa una regla de "nunca" o "siempre" se rechaza y detiene el programa salvo que un bloque "Intente:" lo capture.',
    "example": 'Una oración "Por ejemplo," debe cumplirse cuando el programa llega a ella.',
    "zero": "No se puede dividir entre cero.",
    "count": "La cantidad de repeticiones debe ser un número entero no negativo.",
    "rounding": "No se puede redondear con un paso nulo o negativo, ni calcular raíces inválidas.",
    "file": "Un archivo leído debe existir y uno escrito debe poder abrirse para escritura.",
    "missing_item": "Solo se puede cambiar una posición existente de una lista, numerada desde 1 hasta la cantidad de elementos.",
    "missing_entry": 'Una entrada de un mapa solo existe tras añadirla con "Fije la entrada para ... en ... a ...".',
    "removed": "Una cosa eliminada no puede volver a usarse.",
    "fail": '"Falle porque" detiene el programa salvo que un bloque "Intente:" alrededor lo capture.',
    "loop_limit": 'Un bucle "Mientras" debe terminar: se detiene tras 1.000.000 de rondas.',
    "depth": "Un verbo o un cálculo puede usarse a sí mismo hasta 2,000 niveles, y las reacciones pueden provocar otras hasta 200 niveles.",
    "library_run": "El fallo proviene de la biblioteca externa, no del programa.",
    "keep_rounds": "Los valores mantenidos deben estabilizarse en diez rondas.",
    "kept": "Un valor mantenido por su propia regla no puede cambiarse directamente.",
    "promise_form": 'Una promesa se escribe "En todos los casos, ...", "Este verbo solo funciona cuando ...", "Al tener éxito, ...", "Al final, ..." o "En cada ronda, ...".',
    "promise_broken": "Una promesa debe cumplirse para todos los valores posibles que el programa pueda recibir.",
    "promise_unknown": "Una promesa debe poder demostrarse a partir de lo que el programa declara.",
    "promise_changes": 'Un verbo que promete no cambiar nada no puede modificar propiedades ni variables, tampoco mediante verbos o reacciones.',
    "promise_precondition": 'Cada uso de un verbo o cálculo con "solo funciona cuando" debe demostrar que su condición se cumple.',
    "promise_rule": "Toda regla de nunca o siempre debe mantenerse en cada cambio a esa propiedad.",
    "privacy": "Un valor privado o confidencial no puede divulgarse al exterior.",
    "capability": "Un verbo solo puede usar las capacidades que tiene permitidas.",
    "contract": "Una implementación debe cumplir todas las promesas de su contrato.",
    "authority": "Una acción restringida requiere un actor autorizado.",
    "evidence": "La evidencia verificada no puede depender solo de una opinión no confirmada.",
    "accessibility": "Los estilos y controles deben cumplir las reglas de accesibilidad.",
    "policy": "Una política debe tener reglas consistentes y una regla por defecto.",
}


SPANISH_KEY_DIAGNOSTICS: dict[str, tuple[str, str]] = {
    "unknown_variable": (
        "Este nombre se usa antes de presentarlo.",
        "Preséntalo con una oración que empiece por «Sea» antes de usarlo.",
    ),
    "types": (
        "Este valor no corresponde al tipo indicado.",
        "Comprueba que el valor y el tipo sean compatibles.",
    ),
    "sentence_form": (
        "Esta oración no sigue una forma admitida.",
        "Reescríbela con uno de los modelos de la guía del lenguaje.",
    ),
    "period": (
        "Falta el punto final de una oración.",
        "Añade un punto al final de la oración.",
    ),
    "colon": (
        "Una oración que abre un bloque termina con dos puntos (:).",
        "Añade dos puntos al final y sangra el bloque debajo.",
    ),
    "indent": (
        "Las líneas de este bloque no están alineadas.",
        "Indenta todas las líneas del bloque con la misma cantidad de espacios.",
    ),
    "tabs": (
        "Esta línea usa tabulaciones para la sangría.",
        "Usa espacios en lugar de tabulaciones.",
    ),
    "article": (
        "Aquí el nombre necesita un artículo.",
        "Añade «un», «una», «el» o «la» antes del nombre.",
    ),
    "reserved": (
        "Este nombre ya es una palabra reservada del lenguaje.",
        "Elige otro nombre.",
    ),
    "unknown": (
        "Este nombre se usa antes de presentarlo.",
        "Presenta el nombre antes de usarlo.",
    ),
    "unknown_kind": (
        "Este tipo se usa antes de describirlo.",
        "Describe el tipo antes de usarlo.",
    ),
    "unknown_property": (
        "Esta cosa no tiene esa propiedad.",
        "Revisa las propiedades declaradas para su tipo.",
    ),
    "unknown_adjective": (
        "Este adjetivo no está definido para ese tipo.",
        "Decláralo primero con «Un <tipo> puede ser <adjetivo>.» o «... es <adjetivo> cuando ...».",
    ),
    "unknown_verb": (
        "Este verbo se usa antes de definirlo.",
        "Define el verbo con «Para ...:» antes de llamarlo.",
    ),
    "taken": (
        "Este nombre ya tiene otro significado en este punto.",
        "Elige un nombre distinto.",
    ),
    "shared": (
        "Este nombre pertenece a un capítulo que no lo comparte.",
        "Añádelo a «Este capítulo comparte solo ...» en ese capítulo.",
    ),
    "share_list": (
        "Este capítulo no puede compartir uno de los nombres de su lista.",
        "Comparte solo lo que este archivo define en su nivel superior con un único significado. Una propiedad se "
        "comparte junto con su tipo, así que no va en la lista.",
    ),
    "chapter": (
        "No se pudo encontrar o abrir el capítulo indicado.",
        "Comprueba que el archivo del capítulo exista junto al programa.",
    ),
    "top_level": (
        "Las definiciones van en el nivel superior, no dentro de un bloque.",
        "Mueve esta definición fuera del bloque.",
    ),
    "empty_block": (
        "Este bloque no tiene ninguna instrucción.",
        "Añade al menos una instrucción con sangría debajo.",
    ),
    "otherwise": (
        "«Si no:» debe ir justo después de un bloque «Si:», con la misma sangría.",
        "Alinea «Si no:» con su «Si».",
    ),
    "try": (
        "Un bloque «Intente:» debe ir seguido de «Si eso falla:» con la misma sangría.",
        "Añade «Si eso falla:» justo debajo de «Intente:».",
    ),
    "zero": (
        "No se puede dividir entre cero.",
        "Comprueba que el divisor no sea cero antes de dividir.",
    ),
    "division_by_zero": (
        "No se puede dividir entre cero.",
        "Comprueba que el divisor no sea cero antes de dividir.",
    ),
    "rule_broken": (
        "Este cambio rompería una regla declarada.",
        "Ajusta el valor o protege el cambio con «Intente:».",
    ),
    "broken_rule": (
        "Este cambio rompería una regla declarada.",
        "Ajusta el valor o protege el cambio con «Intente:».",
    ),
    "example": (
        "Este ejemplo no se cumple.",
        "Revisa el valor real frente a la condición del ejemplo.",
    ),
    "missing_item": (
        "No existe un elemento en esa posición de la lista.",
        "Comprueba la cantidad de elementos antes de cambiar esa posición.",
    ),
    "missing_entry": (
        "No existe esa clave en el mapa.",
        "Añade primero la clave con «Fije la entrada para ... en ... a ...».",
    ),
    "count": (
        "La cantidad de repeticiones debe ser un número entero no negativo.",
        "Usa un número entero mayor o igual que cero.",
    ),
    "bad_count": (
        "La cantidad de repeticiones debe ser un número entero no negativo.",
        "Usa un número entero mayor o igual que cero.",
    ),
    "fail": (
        "El programa se detuvo con un fallo no capturado.",
        "Envuelve la llamada en «Intente:» / «Si eso falla:» si deseas recuperarte.",
    ),
    "loop_limit": (
        "El bucle «Mientras» superó el límite de 1.000.000 de rondas.",
        "Comprueba que la condición del bucle pueda volverse falsa.",
    ),
    "depth": (
        "Se superó el límite de 200 llamadas o reacciones anidadas.",
        "Revisa que las llamadas o reacciones no formen un ciclo sin fin.",
    ),
    "answer_paths": (
        "No todos los caminos de este cálculo devuelven una respuesta.",
        "Asegúrate de que cada rama termine con «La respuesta es ...».",
    ),
    "working_out": (
        "Un cálculo no puede cambiar el mundo ni decir texto.",
        "Usa solo variables locales y «La respuesta es ...» dentro de «Para calcular».",
    ),
    "promise_effects": (
        "Este verbo promete no producir efectos externos, pero realiza una acción externa.",
        "Quita la acción externa o elimina la promesa de no producir efectos externos.",
    ),
    "promise_changes": (
        "Este verbo promete no cambiar el estado, pero modifica un valor guardado.",
        "Quita el cambio o elimina esa promesa.",
    ),
    "promise_precondition": (
        "No se puede garantizar que se cumpla la condición previa del verbo o cálculo aquí.",
        "Comprueba la condición con «Si» antes de usarlo.",
    ),
    "promise_postcondition": (
        "No se cumple la promesa al terminar este verbo o cálculo.",
        "Revisa los pasos para que la condición se cumpla en todos los caminos.",
    ),
    "promise_broken": (
        "Esta promesa no se cumple en todos los casos.",
        "Revisa los valores o añade una condición previa para garantizarla.",
    ),
    "promise_unknown": (
        "No se pudo demostrar esta promesa con la información disponible.",
        "Simplifica la expresión o añade una condición previa o invariante «En cada ronda, ...».",
    ),
    "promise_never_fails": (
        "Este verbo promete no fallar nunca, pero puede fallar aquí.",
        "Maneja el posible fallo o quita la promesa «Este verbo nunca falla.».",
    ),
    "promise_rule": (
        "Este cambio puede romper una regla del tipo.",
        "Asegura con una condición previa que el valor respete la regla.",
    ),
    "workout_pure": (
        "Un cálculo no puede cambiar el mundo ni decir texto.",
        "Usa solo variables locales y «La respuesta es ...» dentro de «Para calcular».",
    ),
    "workout_return": (
        "No todos los caminos de este cálculo devuelven una respuesta.",
        "Asegúrate de que cada rama termine con «La respuesta es ...».",
    ),
    "unused": (
        "Este elemento se declara pero nunca se usa.",
        "Úsalo en el programa o elimínalo si no hace falta.",
    ),
    "unreachable": (
        "Esta instrucción nunca llega a ejecutarse.",
        "Revisa la instrucción anterior que siempre sale del bloque.",
    ),
}

ENGLISH_KEY_DIAGNOSTICS: dict[str, tuple[str, str]] = {
    "unknown_variable": (
        "This name is used before it is introduced.",
        "Introduce it with a 'Let' sentence before using it.",
    ),
    "types": (
        "This value does not fit the stated type.",
        "Check that the value and the type use the same kind of data.",
    ),
    "sentence_form": (
        "This sentence does not follow a supported form.",
        "Rewrite it using one of the forms shown in the language examples.",
    ),
    "period": (
        "A sentence is missing its ending period.",
        "Add a period at the end of the sentence.",
    ),
    "indent": (
        "The lines in this block do not line up.",
        "Indent the block's lines by the same number of spaces.",
    ),
    "article": (
        "A name needs an article here.",
        "Add 'a', 'an', or 'the' before the name.",
    ),
    "reserved": (
        "This name is already a word in the language.",
        "Choose a different name.",
    ),
    "unknown": (
        "This name is used before it is introduced.",
        "Introduce the name before using it.",
    ),
    "unknown_kind": (
        "This kind is used before it is described.",
        "Describe the kind before using it.",
    ),
}

_SPANISH_MESSAGE_PATTERNS: tuple[tuple[re.Pattern, str, str], ...] = (
    (
        re.compile(r"can't divide by zero", re.I),
        "No se puede dividir entre cero.",
        "Comprueba que el divisor no sea cero o protege el cálculo con «Intente:».",
    ),
    (
        re.compile(r"would break a rule", re.I),
        "Este cambio rompería una regla declarada.",
        "Asegura que el nuevo valor cumpla la regla o usa «Intente:».",
    ),
    (
        re.compile(r"There is no item .+ of", re.I),
        "No existe un elemento en esa posición de la lista.",
        "Comprueba la cantidad de elementos antes de modificar la lista.",
    ),
    (
        re.compile(r"can't repeat something .+ times", re.I),
        "La cantidad de repeticiones debe ser un número entero no negativo.",
        "Usa un número entero mayor o igual que 0 en «Repita».",
    ),
    (
        re.compile(r"produces no external effects|external effect", re.I),
        "Este verbo promete no producir efectos externos, pero produce uno.",
        "Elimina la acción externa o quita la promesa «Este verbo no produce efectos externos.».",
    ),
    (
        re.compile(r"never fails", re.I),
        "Este verbo promete no fallar nunca, pero aquí puede fallar.",
        "Evita el posible fallo o quita «Este verbo nunca falla.».",
    ),
    (
        re.compile(r"doesn't hold in every case|does not hold in every case", re.I),
        "Esta promesa no se cumple en todos los casos.",
        "Revisa la condición o los valores que pueden llegar a este punto.",
    ),
    (
        re.compile(r"works only when", re.I),
        "No se ha demostrado que se cumpla la condición previa requerida aquí.",
        "Comprueba la condición con «Si» antes de usar el verbo o el cálculo.",
    ),
    (
        re.compile(r"gives no answer|reaches no answer|every path.*answer", re.I),
        "No todos los caminos de este cálculo devuelven una respuesta.",
        "Añade «La respuesta es ...» en todos los caminos.",
    ),
    (
        re.compile(r"working out.*cannot|cannot.*inside.*work out|changes nothing", re.I),
        "Un cálculo no puede cambiar cosas externas ni decir texto.",
        "Mantén los cambios de estado y «Diga» fuera de «Para calcular».",
    ),
    (
        re.compile(r"not every path|ends without an answer", re.I),
        "No todos los caminos de este cálculo devuelven una respuesta.",
        "Añade «La respuesta es ...» al final.",
    ),
    (
        re.compile(r"belongs to the .+ chapter, which does not share it", re.I),
        "Este nombre pertenece a un capítulo que no lo comparte.",
        "Inclúyelo en «Este capítulo comparte solo ...» dentro de ese capítulo.",
    ),
    (
        re.compile(r"There is no chapter called", re.I),
        "No se encontró el capítulo indicado.",
        "Comprueba el nombre del archivo del capítulo junto al programa.",
    ),
    (
        re.compile(r"This example doesn't hold", re.I),
        "Este ejemplo no se cumple.",
        "Comprueba los valores reales frente a la condición escrita en «Por ejemplo,».",
    ),
)

_HINT_PHRASE_REPLACEMENTS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"\bFor example:", re.I), "Por ejemplo:"),
    (re.compile(r"\bDid you mean\b", re.I), "¿Quiso decir"),
    (re.compile(r"\bIn fact,", re.I), "En realidad,"),
    (re.compile(r"\bNothing was run\.", re.I), "No se ejecutó nada."),
)

_ENGLISH_ONLY_WARNING_KEYS = frozenset({"a_an", "some_plural", "capital", "is_are"})


def translate_hint_phrases_es(hint: str | None) -> str | None:
    if not hint:
        return hint
    out = hint
    for pattern, repl in _HINT_PHRASE_REPLACEMENTS:
        out = pattern.sub(repl, out)
    return out


def spanish_rule_text(key: str | None, fallback: str | None = None) -> str | None:
    if key and key in SPANISH_RULES:
        return SPANISH_RULES[key]
    return fallback


def spanish_rule_line(rule: str, see: str) -> str:
    first = rule.split(" ", 1)[0] if rule else ""
    if rule and not (rule.startswith(('"', "«")) or first[:1].isupper() and first[1:2].isupper()):
        rule = rule[:1].lower() + rule[1:]
    return f"La regla: {rule} (Ver sección {see}.)"


def spanish_place(line: Line, filename: str | None = None) -> str:
    shown = remap_line_from_source_map(line)
    number = shown.number if shown is not None else line.number
    chapter = chapter_of(line)
    if chapter is not None:
        return f"{chapter.file}, línea {number}"
    if line.library:
        return f"línea {number} de la biblioteca {line.library}"
    filename = getattr(getattr(line, "unit", None), "file", None) or filename
    if filename:
        return f"{filename}, línea {number}"
    return f"línea {number}"


def render_mark_es(
    category: str | None,
    where: str | None,
    sentence: str | None,
    col: int | None,
    width: int,
    message: str,
    hint: str | None,
    rule: str | None,
    see: str | None,
    fixed: str | None,
    *,
    warning: bool = False,
    notes: tuple[str, ...] = (),
) -> str:
    head = SPANISH_CATEGORIES.get(category or "grammar", SPANISH_CATEGORIES["grammar"])[0]
    if warning:
        head += ", una sugerencia"
    out = [f"{head} ({where}):" if where else f"{head}:"]
    correction = None
    if sentence is not None:
        lead = len(sentence) - len(sentence.lstrip())
        out += ["", "    " + sentence.strip()]
        if col is not None:
            pad = "    " + " " * max(0, col - lead)
            out.append(pad + "^" * max(1, width))
            correction = correction_under(sentence, col, width, fixed)
            if correction is not None:
                out.append(pad + correction.strip())
    out += ["", "  " + message]
    hint_text = translate_hint_phrases_es(hint)
    if hint_text:
        out.extend("  " + h for h in hint_text.split("\n"))
    if fixed is not None and correction is None and fixed.strip() not in (hint_text or ""):
        out.append("  Escriba: " + fixed.strip())
    out.extend("  " + note for note in notes)
    if rule:
        out.append("  " + spanish_rule_line(rule, see or ""))
    return "\n".join(out)


def render_english_error_es(error: EnglishError, filename: str | None = None, location: bool = True) -> str:
    localize_error(error, "es")
    chapter = chapter_of(error.line)
    where, sentence = None, None
    col, width = error.col, error.width
    if error.line is not None:
        if error.line.source_map is None:
            line_number, sentence, col, width = error.line.physical_at(error.col, error.width)
        else:
            original = error.line.original_at(error.col, error.width)
            if original is not None:
                line_number = original.line
                sentence = error.line.source_map.line_text(original.line)
                col, width = original.column, original.width
            else:
                line_number, sentence, col, width = None, None, None, 1
        if line_number is not None:
            where = f"línea {line_number}"
            if error.line.library:
                where = f"{where} de la biblioteca {error.line.library}"
            elif chapter is not None:
                where = f"{chapter.file}, {where}"
            elif filename:
                where = f"{filename}, {where}"
    notes = []
    for caller in error.trace:
        shown_caller = remap_line_from_source_map(caller)
        caller_text = (shown_caller.text if shown_caller is not None else caller.text).strip()
        notes.append(f"(al ejecutar {spanish_place(caller)}: {caller_text})")
    if chapter is not None and chapter.used_at is not None:
        used = chapter.used_at
        shown_used = remap_line_from_source_map(used)
        used_text = (shown_used.text if shown_used is not None else used.text).strip()
        notes.append(f"(El capítulo {chapter.name} se usa en {spanish_place(used, filename)}: {used_text})")
    fix = error.fix
    fixed = (
        fix["text"]
        if fix is not None and error.line is not None and fix["line"] == error.line.number
        and not isinstance(error.fix_text, tuple)
        else None
    )
    rule_text = spanish_rule_text(getattr(error, "key", None), error.rule)
    return render_mark_es(
        error.category,
        where if location else None,
        sentence,
        col,
        width,
        error.message,
        error.hint,
        rule_text,
        error.see,
        fixed,
        notes=tuple(notes),
    )


def render_problem_es(problem, filename: str | None = None) -> str:
    where = f"línea {problem.line}"
    if problem.file:
        where = f"{problem.file}, {where}"
    elif filename:
        where = f"{filename}, {where}"
    fixed = problem.fix["text"] if problem.fix is not None and problem.fix["line"] == problem.line else None
    rule_text = spanish_rule_text(getattr(problem, "_teach", None), problem.rule)
    return render_mark_es(
        problem.category,
        where,
        problem.sentence,
        problem.col,
        problem.width,
        problem.message,
        problem.hint,
        rule_text,
        problem.see,
        fixed,
        warning=problem.kind == "warning",
    )


def spanish_tally(problems) -> str:
    cant_tell = [
        p for p in problems
        if p.category == "promises" and (
            p.message.startswith("I can't tell") or p.message.startswith("No se pudo demostrar")
        )
    ]
    errors = [p for p in problems if p.kind == "error" and p not in cant_tell]
    suggestions = sum(1 for p in problems if p.kind == "warning" and p not in cant_tell)
    if not errors:
        if cant_tell:
            noun = "promesa" if len(cant_tell) == 1 else "promesas"
            out = f"Hay {len(cant_tell)} {noun} que no se pudieron demostrar."
        else:
            out = "Nada que corregir: todas las oraciones se leen de una sola manera."
    else:
        counts: dict[str, int] = {}
        for problem in errors:
            cat = problem.category or "grammar"
            counts[cat] = counts.get(cat, 0) + 1
        order = list(CATEGORIES)
        parts = [
            f"{n} {SPANISH_CATEGORIES.get(c, SPANISH_CATEGORIES['grammar'])[1]}"
            for c, n in sorted(counts.items(), key=lambda item: (-item[1], order.index(item[0]) if item[0] in order else len(order)))
        ]
        things = "1 cosa" if len(errors) == 1 else f"{len(errors)} cosas"
        out = f"{things} por corregir: " + ", ".join(parts) + "."
        if cant_tell:
            noun = "promesa" if len(cant_tell) == 1 else "promesas"
            out += f" {len(cant_tell)} {noun} sin demostrar."
    if suggestions:
        out += f" {suggestions} {'sugerencia' if suggestions == 1 else 'sugerencias'}."
    return out


def lookup_spanish_message(key: str | None, english_message: str) -> tuple[str, str] | None:
    if key and key in SPANISH_KEY_DIAGNOSTICS:
        return SPANISH_KEY_DIAGNOSTICS[key]
    for pattern, msg, hint in _SPANISH_MESSAGE_PATTERNS:
        if pattern.search(english_message or ""):
            return msg, hint
    return None


def frontend_error_to_english_error(error: ControlledLanguageError, source: str) -> EnglishError:
    line_num = error.line
    col = error.column
    if line_num is None or col is None:
        line_num, col = line_column(source, error.position)
    lines = source.splitlines()
    raw_text = lines[line_num - 1] if 0 < line_num <= len(lines) else ""
    line_obj = Line(line_num, raw_text, len(raw_text) - len(raw_text.lstrip()), raw=raw_text)
    teach_key = getattr(error, "teach_key", None) or "sentence_form"
    if teach_key not in RULES:
        teach_key = "sentence_form"
    eng = EnglishError(
        error.message,
        line_obj,
        col,
        max(1, error.width),
        error.hint or None,
        teach=teach_key,
    )
    eng.language = error.language
    eng.source_language = error.language
    if error.language == "es":
        eng.rule = spanish_rule_text(teach_key, eng.rule)
    return eng


def localize_error(error: EnglishError, language: str | None) -> EnglishError:
    if language != "es":
        return error
    key = getattr(error, "key", None)
    if getattr(error, "language", None) == "es":
        error.rule = spanish_rule_text(key, error.rule)
        if error.hint:
            error.hint = translate_hint_phrases_es(error.hint)
        return error
    found = lookup_spanish_message(key, getattr(error, "message", ""))
    if found is not None:
        es_msg, es_hint = found
        error.message = es_msg
        if es_hint:
            error.hint = es_hint
        elif error.hint:
            error.hint = translate_hint_phrases_es(error.hint)
    elif error.hint:
        error.hint = translate_hint_phrases_es(error.hint)
    error.rule = spanish_rule_text(key, error.rule)
    error.language = "es"
    return error


def should_suppress_warning(teach_key: str | None, language: str | None) -> bool:
    return language == "es" and teach_key in _ENGLISH_ONLY_WARNING_KEYS


def localize_problem(problem, language: str | None, teach_key: str | None = None):
    if language != "es":
        return problem
    problem._language = "es"
    if teach_key:
        problem._teach = teach_key
    found = lookup_spanish_message(teach_key, problem.message)
    if found is not None:
        es_msg, es_hint = found
        if not _looks_spanish(problem.message):
            problem.message = es_msg
        if es_hint and not _looks_spanish(problem.hint or ""):
            problem.hint = es_hint
    if problem.hint:
        problem.hint = translate_hint_phrases_es(problem.hint)
    problem.rule = spanish_rule_text(teach_key, problem.rule)
    return problem


def _looks_spanish(text: str) -> bool:
    if not text:
        return False
    return bool(re.search(r"[áéíóúñ¿¡«»]|se esperaba|no se |falta |el tipo|la variable|este verbo|un bloque", text, re.I))


def remap_line_from_source_map(line: Line | None) -> Line | None:
    if line is None or getattr(line, "source_map", None) is None:
        return line
    origin = line.original_at(None)
    if origin is None:
        origin = line.original_at(0, max(1, len(line.text)))
    if origin is None:
        return line
    source_text = line.source_map.line_text(origin.line)
    if source_text is None:
        return line
    return Line(origin.line, source_text, origin.column, raw=source_text, unit=line.unit)


def remap_proof_results(proved):
    if not isinstance(proved, tuple) or len(proved) != 3:
        return proved
    results, proved_rules, compiler = proved
    if not isinstance(results, (list, tuple)):
        return proved
    source_map = getattr(getattr(compiler, "main", None), "source_map", None)
    if source_map is None:
        return proved
    mapped = []
    changed = False
    for result in results:
        native_line = getattr(result, "line", None)
        remapped_line = remap_line_from_source_map(native_line)
        if remapped_line is not native_line:
            shown = copy(result)
            shown.line = remapped_line
            mapped.append(shown)
            changed = True
        else:
            mapped.append(result)
    if not changed:
        return proved
    return type(results)(mapped), proved_rules, compiler
