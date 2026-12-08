import factory

from app.explorations.model import Exploration

# One unique-name pool with data products: both write to abstract_data_products.
from .data_product import fake
from .domain import DomainFactory
from .user import UserFactory


class ExplorationFactory(factory.alchemy.SQLAlchemyModelFactory):
    class Meta:
        model = Exploration

    id = factory.Faker("uuid4")
    name = factory.Sequence(lambda _: fake.unique.word())
    namespace = factory.Sequence(lambda _: fake.unique.word())
    description = factory.Faker("text", max_nb_chars=20)
    domain = factory.SubFactory(DomainFactory)
    owner = factory.SubFactory(UserFactory)
