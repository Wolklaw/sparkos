"""EN and FR text for the Spark Install window and its review sentences.

Every key has both languages (a test checks it). `t(key, lang, **fields)` picks the language:
the one passed in, else `lang.ui_language()` (SPARK_LANG, then the locale variables).
"""

import lang as _lang      # spark-common, vendored next to the package (build.sh)

EN = {
    # window chrome
    "window_title": "Spark Install",
    "back": "Back",
    "next": "Next",
    "connecting": "Connecting to the installer...",
    "connect_failed": ("The installer could not reach its backend. Restart the computer from "
                       "the USB stick and try again."),
    # the Failed page
    "failed_title": "The install did not finish",
    "failed_text": ("Your disk may have changed before it stopped. Send the logs below with a "
                    "bug report."),
    "failed_logs": "Logs",
    "failed_close": "Close",
    "lost_backend": "The installer lost its connection to its backend.",
    "install_failed": "The install stopped with an error.",
    "install_stalled": "The install has stopped reporting progress. It may be stuck.",
    "install_running": ("The install is running. Do not switch the computer off. This window stays "
                        "open until the install is done."),
    "call_timeout": "The installer did not answer in time.",
    # Welcome
    "welcome_title": "Welcome",
    "welcome_intro": ("This installs SparkOS on this computer. No disk changes until you confirm "
                      "the list at the end."),
    "welcome_installer_language": "Installer language",
    "welcome_language": "System language",
    "welcome_language_failed": "The system language could not be set.",
    "welcome_graphics": "Graphics",
    "welcome_gparted": "Edit partitions",
    "welcome_gparted_text": ("Opens GParted to change partitions. The Disk page reads the new "
                             "layout when GParted closes."),
    "welcome_scan_failed": "The disks could not be scanned. Try again from the Disk page.",
    "welcome_no_uefi": ("This computer does not start in UEFI mode. SparkOS needs UEFI. Turn it on "
                        "in the firmware settings, then start again."),
    "welcome_low_memory": "This computer has less than 8 GB of memory. SparkOS needs 8 GB to install.",
    "welcome_shut_down": "Shut down",
    "welcome_bitlocker_title": "BitLocker is on a disk in this computer.",
    "welcome_bitlocker_lead": "It can interrupt the install. Do one of these first:",
    "welcome_bitlocker_a": "a) Disconnect that drive.",
    "welcome_bitlocker_b": "b) Turn off BitLocker in Windows.",
    "welcome_bitlocker_c": "c) Delete the partition, if you no longer need it.",
    "welcome_bitlocker_unknown": ("The check for BitLocker could not run. Make sure no BitLocker "
                                  "partition is on the disk you choose."),
    # Keyboard
    "keyboard_title": "Keyboard",
    "keyboard_intro": ("Pick the layout of the keyboard you type on. The live session switches to "
                       "it at once."),
    "keyboard_layout": "Layout",
    "keyboard_try": "Try it here",
    "keyboard_refused": "The installer did not accept this layout.",
    "keyboard_write_failed": ("The layout is set for this session, but the compositor setting could "
                              "not be saved."),
    # Time zone
    "timezone_title": "Time zone",
    "timezone_intro": "Type a city or a region, for example Paris or Europe.",
    "timezone_search": "Search",
    "timezone_none": "No time zone matches.",
    "timezone_chosen": "Time zone: {zone}",
    "timezone_refused": "The installer did not accept this time zone.",
    # Account
    "account_title": "Account",
    "account_intro": ("This is the first account. It is an administrator: it can install software "
                      "and change the system."),
    "account_name": "Full name",
    "account_user": "User name",
    "account_user_hint": "Lowercase letters, digits, _ and -. Starts with a letter.",
    "account_password": "Password",
    "account_confirm": "Password again",
    "account_err_name": "Enter a full name.",
    "account_err_user": ("The user name must start with a letter and use only lowercase letters, "
                         "digits, _ and -."),
    "account_err_reserved": "That user name is reserved by the system.",
    "account_err_short": "The password needs at least {min} characters.",
    "account_err_mismatch": "The two passwords are not the same.",
    "account_refused": "The installer did not accept this account:",
    # Look
    "look_title": "Look",
    "look_intro": ("Pick how the installer and the new system look. The installer changes at once."),
    "look_theme": "Theme",
    "look_dark": "Dark",
    "look_light": "Light",
    "look_glitch": "Glitch",
    "look_glitch_text": "The magenta and cyan slip on the headings. Off for a plain look.",
    "look_failed": "The look could not be saved.",
    # review sentences (storage.py)
    "erase": "Erases everything on {disk} ({size})",
    "install_whole": "Installs SparkOS on {disk} ({disk_size})",
    "install_free": "Installs SparkOS in the free space on {disk} ({disk_size})",
    "shrink": "Shrinks {part} on {disk} ({disk_size}) from {old} to {new}",
    "delete": "Deletes {part} ({size}) on {disk} ({disk_size})",
    "encrypt": "Encrypts SparkOS with your passphrase. A lost passphrase means lost data.",
    "too_little": "Not enough space for SparkOS. It needs {required}; this choice leaves {free}.",
    "cant_shrink": "Windows says this partition can't shrink further.",
    "cant_shrink_now": "This partition can't be shrunk right now.",
    "bitlocker": "BitLocker is on this partition. Turn off BitLocker in Windows first.",
    "locked": "This partition is encrypted and locked. Unlock it first.",
    "in_use": "The installer is on this partition.",
    # Disk page
    "disk_title": "Disk",
    "disk_intro": ("Pick the disk for SparkOS. Nothing is erased or resized until you confirm the "
                   "list at the end."),
    "disk_list": "Disks",
    "disk_free": "Free space: {size}",
    "disk_scenario_whole": "Use the whole disk (erases everything on it)",
    "disk_scenario_free": "Install next to what is there, in free space",
    "disk_scenario_room": "Make room: shrink or delete partitions",
    "disk_partitions": "Partitions",
    "disk_shrink": "Size after shrinking",
    "disk_delete": "Delete this partition",
    "disk_encrypt": "Encrypt the disk with a passphrase",
    "disk_pass": "Passphrase",
    "disk_pass_again": "Passphrase again",
    "disk_pass_warn": "A lost passphrase means lost data. SparkOS cannot recover it.",
    "disk_pass_short": "The passphrase needs at least 8 characters.",
    "disk_pass_mismatch": "The two passphrases do not match.",
    "disk_changed": "The disks changed since you chose. Check your choices.",
    "disk_scan_failed": "The disks could not be scanned. Try again.",
    "disk_check_failed": "The disks could not be checked. Try again.",
    "disk_try_again": "Try again",
    # Review, Installing, Done (Task 7)
    "review_title": "Review",
    "review_intro": ("This is what the install will do. Check the lines under Erases or changes "
                     "data before you press Install."),
    "review_group_destructive": "Erases or changes data",
    "review_group_safe": "Installs",
    "review_install": "Install",
    "review_check_failed": "The disks could not be checked. Go back to Disk and try again.",
    "review_not_ready": "The choices are not ready yet. Go back to Disk to check them.",
    "install_refused": "The install did not start. Check the disks and try again.",
    "progress_title": "Installing",
    "progress_starting": "Starting the install...",
    "progress_step": "Step {step} of {steps}",
    "progress_wait": "Do not switch the computer off.",
    "done_title": "SparkOS is installed",
    "done_text": "Take the USB stick out, then restart the computer.",
    "done_restart": "Restart",
    "restart_failed": "The computer did not restart. Turn it off with the power button, then take the stick out.",
    "failed_save": "Save logs",
    "failed_restart": "Restart",
    "failed_saved": "The logs are saved to the folder.",
    "failed_save_failed": ("The logs could not be saved to that folder. Choose a folder on a USB "
                           "drive you can write to."),
    "failed_save_pick": "Choose the USB drive for the logs",
    "failed_no_logs": "There are no log files to save.",
    "failed_log_unreadable": "{name} could not be read.",
    "failed_logs_unreadable": "The logs could not be read.",
}

FR = {
    "window_title": "Spark Install",
    "back": "Retour",
    "next": "Suivant",
    "connecting": "Connexion à l'installateur...",
    "connect_failed": ("L'installateur n'a pas pu joindre son service. Redémarrez l'ordinateur "
                       "depuis la clé USB et réessayez."),
    "failed_title": "L'installation ne s'est pas terminée",
    "failed_text": ("Le disque a pu être modifié avant l'arrêt. Joignez les journaux ci-dessous "
                    "à un rapport de bogue."),
    "failed_logs": "Journaux",
    "failed_close": "Fermer",
    "lost_backend": "L'installateur a perdu sa connexion à son service.",
    "install_failed": "L'installation s'est arrêtée à cause d'une erreur.",
    "install_stalled": "L'installation ne signale plus sa progression. Elle est peut-être bloquée.",
    "install_running": ("L'installation est en cours. N'éteignez pas l'ordinateur. Cette fenêtre "
                        "reste ouverte jusqu'à la fin de l'installation."),
    "call_timeout": "L'installateur n'a pas répondu à temps.",
    # Bienvenue
    "welcome_title": "Bienvenue",
    "welcome_intro": ("Ceci installe SparkOS sur cet ordinateur. Aucun disque ne change avant que "
                      "vous confirmiez la liste à la fin."),
    "welcome_installer_language": "Langue de l'installateur",
    "welcome_language": "Langue du système",
    "welcome_language_failed": "La langue du système n'a pas pu être réglée.",
    "welcome_graphics": "Graphismes",
    "welcome_gparted": "Modifier les partitions",
    "welcome_gparted_text": ("Ouvre GParted pour modifier les partitions. La page Disque relit la "
                             "nouvelle disposition à la fermeture de GParted."),
    "welcome_scan_failed": "Les disques n'ont pas pu être analysés. Réessayez depuis la page Disque.",
    "welcome_no_uefi": ("Cet ordinateur ne démarre pas en mode UEFI. SparkOS a besoin de l'UEFI. "
                        "Activez-le dans les réglages du micrologiciel, puis recommencez."),
    "welcome_low_memory": "Cet ordinateur a moins de 8 Go de mémoire. SparkOS a besoin de 8 Go pour s'installer.",
    "welcome_shut_down": "Éteindre",
    "welcome_bitlocker_title": "BitLocker est activé sur un disque de cet ordinateur.",
    "welcome_bitlocker_lead": "Elle peut interrompre l'installation. Faites d'abord l'une de ces actions :",
    "welcome_bitlocker_a": "a) Débranchez ce disque.",
    "welcome_bitlocker_b": "b) Désactivez BitLocker dans Windows.",
    "welcome_bitlocker_c": "c) Supprimez la partition, si vous n'en avez plus besoin.",
    "welcome_bitlocker_unknown": ("La recherche de BitLocker n'a pas pu se faire. Vérifiez qu'aucune "
                                  "partition BitLocker ne se trouve sur le disque choisi."),
    # Clavier
    "keyboard_title": "Clavier",
    "keyboard_intro": ("Choisissez la disposition du clavier que vous utilisez. La session en direct "
                       "passe à cette disposition tout de suite."),
    "keyboard_layout": "Disposition",
    "keyboard_try": "Essayez ici",
    "keyboard_refused": "L'installateur n'a pas accepté cette disposition.",
    "keyboard_write_failed": ("La disposition est active pour cette session, mais le réglage du "
                              "compositeur n'a pas pu être enregistré."),
    # Fuseau horaire
    "timezone_title": "Fuseau horaire",
    "timezone_intro": "Tapez une ville ou une région, par exemple Paris ou Europe.",
    "timezone_search": "Rechercher",
    "timezone_none": "Aucun fuseau horaire ne correspond.",
    "timezone_chosen": "Fuseau horaire : {zone}",
    "timezone_refused": "L'installateur n'a pas accepté ce fuseau horaire.",
    # Compte
    "account_title": "Compte",
    "account_intro": ("C'est le premier compte. C'est un administrateur : il peut installer des "
                      "logiciels et modifier le système."),
    "account_name": "Nom complet",
    "account_user": "Nom d'utilisateur",
    "account_user_hint": "Lettres minuscules, chiffres, _ et -. Commence par une lettre.",
    "account_password": "Mot de passe",
    "account_confirm": "Mot de passe à nouveau",
    "account_err_name": "Entrez un nom complet.",
    "account_err_user": ("Le nom d'utilisateur doit commencer par une lettre et ne contenir que des "
                         "lettres minuscules, des chiffres, _ et -."),
    "account_err_reserved": "Ce nom d'utilisateur est réservé par le système.",
    "account_err_short": "Le mot de passe doit comporter au moins {min} caractères.",
    "account_err_mismatch": "Les deux mots de passe ne sont pas identiques.",
    "account_refused": "L'installateur n'a pas accepté ce compte :",
    # Apparence
    "look_title": "Apparence",
    "look_intro": ("Choisissez l'apparence de l'installateur et du nouveau système. L'installateur "
                   "change tout de suite."),
    "look_theme": "Thème",
    "look_dark": "Sombre",
    "look_light": "Clair",
    "look_glitch": "Glitch",
    "look_glitch_text": "Le décalage magenta et cyan des titres. Désactivé pour un rendu simple.",
    "look_failed": "L'apparence n'a pas pu être enregistrée.",
    "erase": "Efface tout sur {disk} ({size})",
    "install_whole": "Installe SparkOS sur {disk} ({disk_size})",
    "install_free": "Installe SparkOS dans l'espace libre sur {disk} ({disk_size})",
    "shrink": "Réduit {part} sur {disk} ({disk_size}) de {old} à {new}",
    "delete": "Supprime {part} ({size}) sur {disk} ({disk_size})",
    "encrypt": "Chiffre SparkOS avec votre phrase secrète. Une phrase perdue signifie des données perdues.",
    "too_little": "Pas assez de place pour SparkOS. Il faut {required} ; ce choix en laisse {free}.",
    "cant_shrink": "Windows indique que cette partition ne peut pas être réduite davantage.",
    "cant_shrink_now": "Cette partition ne peut pas être réduite pour le moment.",
    "bitlocker": "BitLocker est activé sur cette partition. Désactivez BitLocker dans Windows d'abord.",
    "locked": "Cette partition est chiffrée et verrouillée. Déverrouillez-la d'abord.",
    "in_use": "L'installateur se trouve sur cette partition.",
    # Disk page
    "disk_title": "Disque",
    "disk_intro": ("Choisissez le disque pour SparkOS. Rien n'est effacé ni redimensionné avant "
                   "que vous ne confirmiez la liste à la fin."),
    "disk_list": "Disques",
    "disk_free": "Espace libre : {size}",
    "disk_scenario_whole": "Utiliser tout le disque (efface tout ce qu'il contient)",
    "disk_scenario_free": "Installer à côté de l'existant, dans l'espace libre",
    "disk_scenario_room": "Faire de la place : réduire ou supprimer des partitions",
    "disk_partitions": "Partitions",
    "disk_shrink": "Taille après réduction",
    "disk_delete": "Supprimer cette partition",
    "disk_encrypt": "Chiffrer le disque avec une phrase secrète",
    "disk_pass": "Phrase secrète",
    "disk_pass_again": "Phrase secrète à nouveau",
    "disk_pass_warn": "Une phrase perdue signifie des données perdues. SparkOS ne peut pas la récupérer.",
    "disk_pass_short": "La phrase secrète doit compter au moins 8 caractères.",
    "disk_pass_mismatch": "Les deux phrases secrètes ne correspondent pas.",
    "disk_changed": "Les disques ont changé depuis votre choix. Vérifiez vos choix.",
    "disk_scan_failed": "Les disques n'ont pas pu être analysés. Réessayez.",
    "disk_check_failed": "Les disques n'ont pas pu être vérifiés. Réessayez.",
    "disk_try_again": "Réessayer",
    # Review, Installing, Done (Task 7)
    "review_title": "Vérification",
    "review_intro": ("Voici ce que l'installation va faire. Vérifiez les lignes sous Modifie ou "
                     "efface des données avant de lancer l'installation."),
    "review_group_destructive": "Modifie ou efface des données",
    "review_group_safe": "Installe",
    "review_install": "Installer",
    "review_check_failed": "Les disques n'ont pas pu être vérifiés. Revenez au disque et réessayez.",
    "review_not_ready": "Les choix ne sont pas encore prêts. Revenez au disque pour les vérifier.",
    "install_refused": "L'installation n'a pas démarré. Vérifiez les disques et réessayez.",
    "progress_title": "Installation en cours",
    "progress_starting": "Démarrage de l'installation...",
    "progress_step": "Étape {step} sur {steps}",
    "progress_wait": "N'éteignez pas l'ordinateur.",
    "done_title": "SparkOS est installé",
    "done_text": "Retirez la clé USB, puis redémarrez l'ordinateur.",
    "done_restart": "Redémarrer",
    "restart_failed": ("L'ordinateur n'a pas redémarré. Éteignez-le avec le bouton d'alimentation, "
                       "puis retirez la clé USB."),
    "failed_save": "Enregistrer les journaux",
    "failed_restart": "Redémarrer",
    "failed_saved": "Les journaux sont enregistrés dans le dossier.",
    "failed_save_failed": ("Les journaux n'ont pas pu être enregistrés dans ce dossier. Choisissez "
                           "un dossier sur une clé USB où vous pouvez écrire."),
    "failed_save_pick": "Choisissez la clé USB pour les journaux",
    "failed_no_logs": "Il n'y a aucun fichier de journal à enregistrer.",
    "failed_log_unreadable": "{name} n'a pas pu être lu.",
    "failed_logs_unreadable": "Les journaux n'ont pas pu être lus.",
}

TABLES = {"en": EN, "fr": FR}

_chosen = None      # the installer's own language, once the user picks one (Welcome's switch)
_live = {}          # slot -> (apply, render): what follows the language, see follow()


def set_language(code) -> None:
    """The installer's language: 'en' or 'fr'. None goes back to the PC's language. The pages
    are not redrawn until retranslate() runs."""
    global _chosen
    _chosen = None if code is None else ("fr" if code == "fr" else "en")


def current() -> str:
    """The language the installer speaks now: 'fr' or 'en'."""
    return _chosen or ("fr" if _lang.ui_language() == "fr" else "en")


def table(language=None) -> dict:
    """The table for a language code; anything but 'fr' is English. No code: the current one."""
    return TABLES.get(language or current(), EN)


def t(key: str, language=None, **fields) -> str:
    text = table(language)[key]
    return text.format(**fields) if fields else text


def follow(apply, render, slot=None) -> None:
    """Shows render() through apply(text) now, and again on every retranslate(). A label, button
    or accessible name that must follow the language is set through here. A slot replaces the
    entry it names (a message label keeps only its latest text); without one the entry is new."""
    _live[slot if slot is not None else object()] = (apply, render)
    apply(render())


def show(apply, key, **fields) -> None:
    """follow() for a catalogue key: apply(strings.t(key, **fields)), kept in the current language."""
    follow(apply, lambda: t(key, **fields))


def retranslate() -> None:
    """Re-renders everything set through follow(), in the current language."""
    for apply, render in list(_live.values()):
        apply(render())
