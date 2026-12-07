from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("orders", "0012_debtexclusion_commission"),
    ]

    operations = [
        migrations.AlterField(
            model_name="debtexclusion",
            name="reason",
            field=models.CharField(
                choices=[("barter", "Бартер"), ("internal", "Свой / внутренний клиент"),
                         ("dispute", "Спорный, решается отдельно"),
                         ("commission", "Комиссионер, оплата по отчёту"),
                         ("closed", "Закрыт вручную — не учитывать в отчётах"), ("other", "Другое")],
                default="other", max_length=20, verbose_name="Причина",
            ),
        ),
    ]
