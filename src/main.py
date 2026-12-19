"""AI Business Agent — menu interactif en ligne de commande.

Les réponses locales et la recherche d'entreprises fonctionnent sans API OpenAI.
Le mode IA est facultatif, configuré et confirmé par l'utilisateur.
"""

try:
    from src.devis import calculer_devis_interactif
    from src.prospection import prospecter
    from src.ia import assistant_ia
except ImportError:  # lancement direct : python3 src/main.py
    from devis import calculer_devis_interactif
    from prospection import prospecter
    from ia import assistant_ia


def demander_texte(message: str) -> str:
    """Demande une réponse non vide à l'utilisateur."""
    while True:
        reponse = input(message).strip()
        if reponse:
            return reponse
        print("Veuillez saisir une réponse avant de continuer.")


def rechercher_idee_business() -> None:
    """Propose une première piste à partir d'un domaine choisi."""
    domaine = demander_texte("Quel domaine ou centre d'intérêt vous intéresse ? ")
    print("\nPiste de business :")
    print(f"Créer un service spécialisé dans {domaine}, destiné aux petites entreprises.")
    print("Commencez par interroger quelques clients potentiels pour vérifier leur besoin.\n")


def analyser_marche() -> None:
    """Affiche une trame simple pour commencer une analyse de marché."""
    marche = demander_texte("Quel produit, service ou marché voulez-vous analyser ? ")
    print(f"\nTrame d'analyse pour : {marche}")
    print("- Clients : qui pourrait acheter ce produit ou service ?")
    print("- Besoin : quel problème cherchent-ils à résoudre ?")
    print("- Concurrence : quelles solutions utilisent-ils déjà ?")
    print("- Différenciation : qu'est-ce qui rendrait votre offre utile ou différente ?")
    print("- Validation : comment tester l'idée avec de vrais clients ?\n")


def creer_publication_facebook() -> None:
    """Rédige un brouillon de publication Facebook à partir d'un sujet."""
    sujet = demander_texte("Quel produit, service ou sujet souhaitez-vous présenter ? ")
    publication = (
        f"Vous cherchez une solution pour {sujet.lower()} ?\n\n"
        f"Nous travaillons sur une façon simple de vous aider. Dites-nous en commentaire "
        f"ce qui compte le plus pour vous à propos de {sujet.lower()} !\n\n"
        "Votre avis nous intéresse. #entrepreneuriat #innovation"
    )
    print("\nBrouillon de publication Facebook :\n")
    print(publication)
    print("\nPensez à vérifier le texte et à l'adapter avant de le publier.\n")


def trouver_idees_revenus() -> None:
    """Présente quelques pistes générales pour générer des revenus."""
    competences = demander_texte("Quelles compétences ou ressources possédez-vous ? ")
    print(f"\nQuelques pistes à explorer avec vos compétences ou ressources ({competences}) :")
    print("1. Proposer une prestation ou du conseil à des clients.")
    print("2. Créer un guide, un modèle ou une formation numérique.")
    print("3. Vendre un produit personnalisé ou fabriqué en petite série.")
    print("4. Mettre en place un abonnement pour un contenu ou service utile.")
    print("Choisissez une piste et vérifiez d'abord que des clients sont prêts à payer.\n")


def afficher_menu() -> None:
    """Affiche les choix disponibles."""
    print("=== AI Business Agent ===")
    print("1. Rechercher une idée de business")
    print("2. Analyser un marché")
    print("3. Créer une publication Facebook")
    print("4. Trouver des idées de revenus")
    print("5. Calculer un devis")
    print("6. Quitter")
    print("7. Rechercher des commerces et préparer un devis")
    print("8. Générer un brouillon avec l’IA (facultatif)")


def main() -> None:
    """Lance le menu et traite les choix jusqu'à la demande de quitter."""
    actions = {
        "1": rechercher_idee_business,
        "2": analyser_marche,
        "3": creer_publication_facebook,
        "4": trouver_idees_revenus,
        "5": calculer_devis_interactif,
        "7": lambda: prospecter(calculer_devis_interactif),
        "8": assistant_ia,
    }

    while True:
        afficher_menu()
        choix = input("Votre choix (1 à 8) : ").strip()

        if choix == "6":
            print("Merci d'avoir utilisé AI Business Agent. À bientôt !")
            break
        if choix in actions:
            actions[choix]()
        else:
            print("Choix invalide. Saisissez un nombre de 1 à 8.\n")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nArrêt du programme. À bientôt !")
