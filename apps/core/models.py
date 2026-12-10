from django.db import models


class State(models.Model):
    """Indian state or union territory reference table."""

    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=10, unique=True)
    slug = models.SlugField(max_length=120, unique=True)
    is_union_territory = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class City(models.Model):
    """City or town belonging to an Indian state or union territory."""

    state = models.ForeignKey(State, on_delete=models.CASCADE, related_name="cities")
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120)
    is_popular = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["state", "slug"], name="unique_city_slug_per_state"),
            models.UniqueConstraint(fields=["state", "name"], name="unique_city_name_per_state"),
        ]
        verbose_name_plural = "cities"

    def __str__(self) -> str:
        return f"{self.name}, {self.state.name}"
